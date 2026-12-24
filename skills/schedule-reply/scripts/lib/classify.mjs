// Decide whether an email is a schedule-input request we should auto-answer,
// which tool it uses, and whether it must be excluded.
//
// KEY: judge only the MAIN (top, unquoted) message — not quoted history. A minutes/
// notification/reply email often quotes an old thread that contained a poll URL; the
// answer URL must appear in the email's own main message, not in the quoted part.

// The supported tools are listed once, in ../tools.json (name, Gmail search domain, answer-URL regex
// with the poll ID as group 1). It is data, not code, so another system that routes mail here can
// read the same file instead of keeping its own copy of the URL patterns.
import { readFileSync } from 'node:fs';

export const TOOLS = JSON.parse(readFileSync(new URL('../tools.json', import.meta.url), 'utf8'))
  .map((t) => ({ ...t, re: new RegExp(t.url, 'i') }));

// Gmail query: inbox only (moving a processed mail out of the inbox is what stops it being picked up
// again), any supported tool's domain, received within gmail.newerThanDays (default 14).
export function searchQuery(cfg) {
  const days = cfg.gmail?.newerThanDays ?? 14;
  return `in:inbox (${TOOLS.map((t) => t.domain).join(' OR ')}) newer_than:${days}d`;
}

// The mail must ask us to *enter* our availability, not merely announce a result.
const REQUEST_KEYWORDS = [
  '入力', 'ご都合', 'ご予定', '御予定', '日程調整', '調整', '回答', '出欠',
  '都合', '候補', 'スケジュール', 'ご記入', '記入をお願い', '入れてください',
];
// Phrases that mark a pure notification / result / minutes share (never auto-answer),
// checked against the MAIN message only.
const NOTIFICATION_ONLY = [
  '日程が確定', '日程が決定', '開催が決定', '確定しました', '決定しました',
  '結果のお知らせ', '締め切りました', '締切ました',
  '議事録', '議事次第', '議題登録', '報告いたします', '作成いたしました',
];

// HTML-only mails (e.g. replies from iPhone Mail) arrive as one long line of markup, where no line-based
// quote boundary can match. Turn markup into lines: a quote becomes a ">" line, a link keeps its URL.
// Only real tags are removed; "<https://…>" and "<a@b>" in plain text stay.
const htmlToLines = (body) => body
  .replace(/<(style|script|head)\b[^>]*>[\s\S]*?<\/\1\s*>/gi, '')
  .replace(/<blockquote\b[^>]*>/gi, '\n>\n')
  .replace(/<a\s[^>]*?href=["']([^"']+)["'][^>]*>/gi, ' $1 ')
  .replace(/<br\b[^>]*>|<\/(div|p|li|tr|h\d)\s*>|<(div|p|li|tr|h\d)\b[^>]*>/gi, '\n')
  .replace(/<\/?[a-z][a-z0-9]*(\s[^>]*)?\/?>/gi, '')
  .replace(/&nbsp;/g, ' ').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');

// Cut the body at the first quote/forward boundary and return the main (top) message.
function mainMessage(body) {
  const lines = htmlToLines(body || '').split(/\r?\n/);
  // A line that starts quoted history / a forwarded-or-reply header block.
  const boundary = new RegExp(
    '^\\s*(' +
      '>' +                                                   // quoted line
      '|\\*?\\s*(差出人|送信者|送信元|From)\\s*[:：]' +          // Outlook sender header (starts quote block)
      '|-{2,}\\s*(Original Message|原文|転送|Forwarded)' +      // "----- Original Message -----" 等
      '|_{5,}$' +                                             // underscore separator
      '|On\\s.+\\swrote:\\s*$' +                              // Gmail English quote header
      '|\\d{4}年\\d{1,2}月\\d{1,2}日.*[:：]\\s*$' +             // Gmail JP quote header "2026年…: "
      '|\\d{4}/\\d{1,2}/\\d{1,2}.*のメール\\s*[:：]\\s*$' +         // Apple Mail JP "2026/12/09 9:19、…のメール:"
    ')', 'i');
  let cut = lines.length;
  for (let i = 0; i < lines.length; i++) {
    if (boundary.test(lines[i].trim())) { cut = i; break; }
  }
  return lines.slice(0, cut).join('\n');
}

function extractEmail(fromHeader) {
  const m = fromHeader.match(/<([^>]+)>/);
  return (m ? m[1] : fromHeader).trim().toLowerCase();
}

// A NOTIFICATION_ONLY keyword doesn't mark the mail as a pure notification if it
// only appears inside a concessive clause ("議事録は追って共有しますが、〜") that
// hands off to a request later in the same sentence. Look at the keyword's own
// sentence (up to the next 。/\n) and require it NOT end in a concessive connector.
function isConcessiveMention(main, keyword) {
  const idx = main.indexOf(keyword);
  if (idx === -1) return false;
  const rest = main.slice(idx);
  const end = rest.search(/[。\n]/);
  const sentence = end === -1 ? rest : rest.slice(0, end);
  return /(ます|でし?)?(が|ものの|けれども)[、,]\s*$/.test(sentence);
}

// ---- Addressee gate ----
// Submitting an answer is visible to everyone on the poll, so it is done unattended only when the mail
// is addressed to the user: one of their addresses is in To, or a salutation line names them
// ("山田先生", "山田様"). Other mails are not answered here, because a poll for other people would
// otherwise get an uninvited row. Among them, viaList marks the ones that reached the user without any of
// their addresses in To or Cc, i.e. through a mailing list (or Bcc). Such a poll may well be for the user, but
// only the content tells: the caller reads the mail, runs --addressed if it is, and asks the user if unclear.
const addrsIn = (h) => (String(h || '').toLowerCase().match(/[^\s<>",;:]+@[^\s<>",;]+/g) || []);

const toLines = (text) => text
  .normalize('NFKC').split(/\r?\n/).map((l) => l.replace(/\s+/g, ' ').trim()).filter(Boolean);

// A salutation line consists of names only: short, no sentence, ends with an honorific, not a "cc:" line.
// The name must be directly followed by the honorific, so "山田" does not match "山田花子先生", and a
// signature (no honorific) never matches.
const HONORIFIC = '(?:先生|教授|准教授|部長|センター長|様|さま|さん|殿)';
export function salutedByName(main, names) {
  const lines = toLines(main).filter((l) => l.length <= 80 && !/[。]/.test(l) && !/\bcc\b/i.test(l)
    && new RegExp(`${HONORIFIC}\\s*(?:侍史|御侍史|机下|御机下)?[\\s、,)]*$`).test(l));
  return names.some((n) => {
    const re = new RegExp(`(?:^|[\\s、,・])(?:${n})\\s?${HONORIFIC}`);
    return lines.some((l) => re.test(l));
  });
}

// self = the user's own addresses (Gmail send-as list). config.addressee adds to it:
//   addresses: more own addresses / names: regexes of how salutations write the name.
const ownSet = (cfg, self) => new Set([...self, ...(cfg.addressee?.addresses || [])].map((a) => a.toLowerCase()));
// Unknown own addresses (self not readable and none configured) prove nothing, so that is not viaList.
const isViaList = (mail, own) => own.size > 0 && ![...addrsIn(mail.to), ...addrsIn(mail.cc)].some((a) => own.has(a));

export function isAddressed(mail, cfg, self = []) {
  const own = ownSet(cfg, self);
  if (addrsIn(mail.to).some((a) => own.has(a))) return true;
  const names = [cfg.displayName, ...(cfg.addressee?.names || [])].filter(Boolean);
  return salutedByName(mainMessage(mail.body), names);
}

// opts.self: own addresses. opts.addressed: the caller has confirmed that the user should answer.
export function classify(mail, cfg, { self = [], addressed = false } = {}) {
  const main = `${mail.subject}\n${mainMessage(mail.body)}`;

  // 1) tool + answer URL — must be in the MAIN message (not quoted history)
  let tool = null, url = null, pollId = null;
  for (const t of TOOLS) {
    const m = main.match(t.re);
    if (m) { tool = t.name; url = m[0]; pollId = m[1]; break; }
  }
  if (!tool) {
    // If a URL exists only in the quoted part, say so; else no URL at all.
    const inQuote = TOOLS.some((t) => t.re.test(mail.body || ''));
    return { matched: false, reason: inQuote
      ? '日程調整ツールのURLは引用（過去スレッド）内のみ＝メインは日程調整依頼でない'
      : `no answer URL of ${TOOLS.map((t) => t.name).join('/')}` };
  }

  // 2) exclusions (checked before "matched" so we can log the skip reason)
  const sender = extractEmail(mail.from);
  const exSenders = (cfg.exclude?.senders || []).map((s) => s.toLowerCase());
  if (exSenders.includes(sender)) {
    return { matched: false, excluded: true, tool, url, pollId,
      excludeReason: `除外リスト（config.exclude.senders）に一致する送信者のためスキップ (${sender})` };
  }
  for (const pat of cfg.exclude?.subjectPatterns || []) {
    if (new RegExp(pat, 'i').test(mail.subject)) {
      return { matched: false, excluded: true, tool, url, pollId,
        excludeReason: `除外件名パターン（config.exclude.subjectPatterns）「${pat}」に一致（該当メールは手動入力）` };
    }
  }

  // 3) main message must be an input request, not a notification/minutes
  const notificationHit = NOTIFICATION_ONLY.find((k) => main.includes(k) && !isConcessiveMention(main, k));
  if (notificationHit) {
    return { matched: false, tool, url, pollId, reason: `通知・議事録・結果共有と判定（メインは入力依頼でない：「${notificationHit}」）` };
  }
  const hasRequest = REQUEST_KEYWORDS.some((k) => main.includes(k));
  if (!hasRequest) {
    return { matched: false, tool, url, pollId, reason: '入力依頼のキーワードなし（共有のみと判断）' };
  }

  // 4) addressed to the user (see "Addressee gate" above)
  if (!addressed && !isAddressed(mail, cfg, self)) {
    const viaList = isViaList(mail, ownSet(cfg, self));
    return { matched: false, notAddressed: true, viaList, tool, url, pollId, sender,
      reason: viaList
        ? 'メーリングリスト宛て（To・Cc に自分のアドレスが無い）。本文を読み、自分も答える調整なら --addressed を付けて答える。分からなければ本人に尋ねる'
        : '本人宛でない（To に自分のアドレスが無く、宛名にも名前が無い）ため自動では答えない。答えるなら --addressed を付ける' };
  }

  return { matched: true, tool, url, pollId, sender };
}
