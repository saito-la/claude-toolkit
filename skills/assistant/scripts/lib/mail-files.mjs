/**
 * ファイルのメール（設定の mailFiles）を読む。Gmail の API で読めないメールボックスを、別の道具が書き出した
 * ファイルで渡すためにある。最初の使い道は、組織の端末で
 * ブラウザの Outlook（OWA）の一覧から書き出したもの。ファイルの形はその出力：
 *   { generated, today, mailbox?, inbox: { total, messages }, sent: { days, messages } }
 *   messages の各通：id・from（送信済みは to）・address・subject・date・time・unread・flagged・pinned・replied・
 *   forwarded・attachment・important・draft・meeting・snippet・link
 *
 * 設定：{ "label": "Outlook", "path": "data/outlook-mail.json", "maxAgeHours": 24 }
 *   path はインスタンスのフォルダからの相対か、~/ で始まる絶対。maxAgeHours（既定 24）より古ければ警告する
 *   doc：{ "id": <Google ドキュメントの ID>, "credential": <documents の資格情報> }。書き出す端末と today.md を作る端末が
 *     違うとき（組織の端末でしか Outlook を読めず、init は別の端末で流す）の受け渡し。書き出す端末で
 *     mail-file-push.mjs が path のファイルを本文に写し、読む側はどの端末でも doc から読む（path は読まない）。
 *     init を流す端末が既に持っている資格情報（logDoc・workDoc のもの）を使えば、そちらで認証を足さずに済む
 *   cover：{ "days": 7, "exclude": <差出人の正規表現>, "excludeSubject": <件名の正規表現> }。返事が抜けてはならない
 *     メールボックス（部署の代表アドレス）の印。exclude は使い手と同じ側の人（部署の代表アドレス自身・使い手・同僚）。
 *     受信トレイの通のうち、返信・転送の印が無く、届いた後に同じ件名で使い手の側が出した通（同じメールボックスの送信済み、
 *     受信トレイにある exclude の人の通）が無く、days 日以内に届き、差出人が exclude に、件名が excludeSubject に
 *     当たらないもの（pendingOf）を、collect.mjs が mailFiles の各 pending に入れ、
 *     check-today.mjs が today.md のどこかで参照されているかを点検する（docs/design.md「受信トレイと下書きの節」）
 *
 * ファイルが無い・読めないときは found: false を返し、理由を warnings に入れる。書き出す道具が動かない端末でも、
 * 同じ設定のまま他の入力源だけで回せるようにするため。
 */
import { readFileSync } from 'fs';
import { isAbsolute } from 'path';
import { instance, expandHome } from './instance.mjs';
import { accessToken, getDoc, batchUpdate } from './google.mjs';

export const localPath = (cfg) => { const raw = expandHome(cfg.path || ''); return isAbsolute(raw) ? raw : instance().file(raw); };

const docText = (doc) => (doc.tabs ? doc.tabs[0].documentTab.body : doc.body).content
  .flatMap((c) => c.paragraph?.elements || []).map((e) => e.textRun?.content || '').join('');

export async function readMailFile(cfg, warnings) {
  const where = cfg.doc?.id ? `Google ドキュメント ${cfg.doc.id}` : localPath(cfg);
  let data;
  try {
    data = cfg.doc?.id
      ? JSON.parse(docText(await getDoc(cfg.doc.id, await accessToken(cfg.doc.credential))))
      : JSON.parse(readFileSync(where, 'utf8'));
  } catch (e) {
    warnings.push(`${cfg.label} のメールのファイルを読めない（${where}）: ${String(e.message).slice(0, 100)}`);
    return { label: cfg.label, found: false };
  }
  const ageH = (Date.now() - Date.parse(data.generated)) / 3_600_000;
  if (!(ageH <= (cfg.maxAgeHours ?? 24))) warnings.push(`${cfg.label} のメールのファイルは ${Math.round(ageH)} 時間前のもの。書き出し直していない`);
  const out = { label: cfg.label, found: true, generated: data.generated, ...(data.mailbox ? { mailbox: data.mailbox } : {}), inbox: data.inbox, sent: data.sent };
  if (cfg.cover) out.pending = pendingOf(out, cfg.cover, data.today);
  return out;
}

/** path のファイルを doc の本文に写す（mail-file-push.mjs から使う）。本文は JSON の1段落だけにする */
export async function pushMailFile(cfg) {
  const text = JSON.stringify(JSON.parse(readFileSync(localPath(cfg), 'utf8')));
  const token = await accessToken(cfg.doc.credential);
  const doc = await getDoc(cfg.doc.id, token);
  const body = doc.tabs ? doc.tabs[0].documentTab.body : doc.body;
  const end = body.content.at(-1).endIndex;
  const requests = [];
  if (end - 1 > 1) requests.push({ deleteContentRange: { range: { startIndex: 1, endIndex: end - 1 } } });
  requests.push({ insertText: { location: { index: 1 }, text } });
  await batchUpdate(cfg.doc.id, token, requests);
  const back = docText(await getDoc(cfg.doc.id, token)).replace(/\n$/, '');
  if (back !== text) throw new Error(`書き込んだ本文を読み戻すと一致しない（${text.length} 文字に対して ${back.length} 文字）`);
  return text.length;
}

// 件名から Re:・Fw: などの前置きを外す
const bare = (s) => (s || '').replace(/^\s*((re|fw|fwd|転送|返信)\s*[:：]\s*)+/i, '').trim();

/** 返事が抜けてはならない通（設定の cover。この関数の冒頭の説明）。today は書き出した日 */
export function pendingOf(file, cover, today) {
  const days = cover.days ?? 7;
  const since = (() => { const d = new Date(`${today || new Date().toISOString().slice(0, 10)}T00:00:00Z`); d.setUTCDate(d.getUTCDate() - days); return d.toISOString().slice(0, 10); })();
  const ours = (m) => !!cover.exclude && new RegExp(cover.exclude).test(m.from || '');
  const skipSubject = cover.excludeSubject ? new RegExp(cover.excludeSubject) : null;
  const inbox = file.inbox?.messages || [];
  // 使い手の側が出した通。返信の印は Outlook から返したときにしか付かない（Gmail から返す・新しく書くと付かない）
  const replies = [...(file.sent?.messages || []), ...inbox.filter(ours)];
  const at = (m) => `${m.date} ${m.time || '00:00'}`;
  return inbox.filter((m) => {
    if (m.replied || m.forwarded || m.draft) return false;
    if (m.meeting && m.meeting !== '会議') return false; // 出席の返答・取り消しは返事が要らない
    if (!m.date || m.date < since) return false;
    if (ours(m) || (skipSubject && skipSubject.test(m.subject || ''))) return false;
    return !replies.some((r) => r !== m && bare(r.subject) === bare(m.subject) && at(r) >= at(m));
  }).map((m) => ({ id: m.id, from: m.from, subject: m.subject, date: m.date, time: m.time, unread: m.unread, link: m.link }));
}

/** today.md の文が通を参照しているか（link は会話 ID を URL に符号化したもの） */
export const mentions = (text, m) => text.includes(m.id) || text.includes(encodeURIComponent(m.id)) || (m.link && text.includes(m.link));
