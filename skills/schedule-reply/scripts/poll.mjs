#!/usr/bin/env node
// AI秘書: 日程調整メール自動回答（tonton / Nextonton / 調整さん / よていくん）— シングルユーザー向け
//
// 1) Gmail inbox を検索（in:inbox + tools.json の各ツールのドメイン。--only なら指定の1通だけを取る）
// 2) 入力依頼か、本人宛かを判定・除外（config.exclude で設定した送信者・件名パターン）
// 3) 回答ページを開き候補日時を取得
// 4) Googleカレンダーの空きを平日8-17時で判定（◯/△/✕。祝日は✕）
// 5) config.displayName の名義で入力・送信（いずれも全自動）
// 6) 変更可能URLをブラウザで開く
// 7) 処理済みメールを "Scheduling" へ移動・既読化
//
// Usage: node poll.mjs [--dry-run] [--verbose] [--config <path>] [--only <GmailメッセージID> [--addressed]] [--no-label]
// --only は指定した1通だけを ID で取って処理する（検索の条件・受信トレイの有無によらない。会話経由の単発依頼と
// 受信メールの自動処理から1通ずつ呼ぶ用。省略時は受信トレイを検索して未処理分を全件処理）。
// --addressed は、本人が答えるべき調整だと呼び出し側が確かめたとき（本人が「これに答えて」と言った、メーリングリスト
// 宛てで本文から自分も答えると分かった等）に --only と併せて付ける。本人宛でないメール（Cc だけ・メーリングリスト）は、これが無ければ答えずに受信トレイに残す。
// --no-label は処理済みのメールにラベルを付けず、受信トレイから外す（と既読化）だけにする。処理の記録を
// 呼び出し側が持つとき（受信メールの自動処理から1通ずつ呼ぶなど）に使う。
//
// 個人データ（config.json・state.jsonl・logs/）は config ファイルと同じディレクトリに置く。
// 既定は ~/.config/schedule-reply/config.json（あればそれ、無ければスクリプト同梱の config.json）。
// スクリプト本体はリポジトリ、個人データはリポジトリ外——と分けておくと、
// git pull・再clone・skillの再配置で個人設定と処理済み記録が巻き添えにならない。
import { readFileSync, existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { homedir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { makeClient, makeGmail, makeCalendar, parseMessage } from './lib/google.mjs';
import { classify, searchQuery } from './lib/classify.mjs';
import { judge, boundingWindow, mergeAbsenceEvents, holidayDates } from './lib/availability.mjs';
import { withBrowser, getAdapter, openForReview } from './lib/browser.mjs';
import { printSummary, candidateLabel, makeFileLogger } from './lib/logger.mjs';
import { loadProcessed, markProcessed } from './lib/state.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const USER_CONFIG = join(process.env.XDG_CONFIG_HOME || join(homedir(), '.config'), 'schedule-reply', 'config.json');
const DEFAULT_CONFIG = existsSync(USER_CONFIG) ? USER_CONFIG : join(HERE, 'config.json');
// Public holidays are read from this calendar unless config.calendar.holidayCalendarId says otherwise ("" = off).
const HOLIDAY_CALENDAR = 'ja.japanese#holiday@group.v.calendar.google.com';

function parseArgs(argv) {
  const a = { dryRun: false, send: false, verbose: false, config: DEFAULT_CONFIG, only: null, noLabel: false, addressed: false };
  for (let i = 2; i < argv.length; i++) {
    if (argv[i] === '--dry-run') a.dryRun = true;
    else if (argv[i] === '--send') a.send = true;
    else if (argv[i] === '--verbose') a.verbose = true;
    else if (argv[i] === '--config') a.config = resolve(argv[++i]);
    else if (argv[i] === '--only') a.only = argv[++i];
    else if (argv[i] === '--no-label') a.noLabel = true;
    else if (argv[i] === '--addressed') a.addressed = true;
  }
  return a;
}

async function main() {
  const args = parseArgs(process.argv);
  if (args.addressed && !args.only) {
    console.error('--addressed は1通を指定する --only と併せて使う（受信トレイの全件に効かせない）。');
    process.exit(1);
  }
  if (!existsSync(args.config)) {
    console.error(`config not found: ${args.config}\n→ mkdir -p ${dirname(USER_CONFIG)} && cp ${join(HERE, 'config.example.json')} ${USER_CONFIG} して自分の値を設定してください。`);
    process.exit(1);
  }
  const cfg = JSON.parse(readFileSync(args.config, 'utf8'));
  // --dry-run forces judge-only; --send forces live; otherwise config decides (safe default).
  const dryRun = args.dryRun ? true : args.send ? false : (cfg.flags?.dryRun ?? true);
  // Personal data lives with the config file, not with the script (see header).
  const dataDir = dirname(args.config);
  const statePath = join(dataDir, 'state.jsonl');
  const flog = makeFileLogger(join(dataDir, 'logs', 'scheduler.log'));
  if (args.verbose) console.error(`config: ${args.config}`);

  // --- Google clients ---
  const gClient = makeClient({ credentialsPath: cfg.gmail.credentialsPath, oauthClientPath: cfg.gmail.oauthClientPath });
  const gmail = makeGmail(gClient);
  const calClient = makeClient({ credentialsPath: cfg.calendar.credentialsPath, oauthClientPath: cfg.calendar.oauthClientPath });
  const calendar = makeCalendar(calClient);

  const canRelabel = gClient.hasScope('https://www.googleapis.com/auth/gmail.modify');
  if (cfg.flags?.relabel && !canRelabel) {
    console.error('⚠ gmail.modify スコープ未付与のため relabel/既読化はスキップします（README「Gmailスコープ拡張」参照）。');
  }

  const processed = loadProcessed(statePath);
  const skips = [];

  // --- 1) search inbox ---
  // --only fetches that one mail by ID (the caller already chose it); otherwise search the inbox.
  // The query is built from tools.json. A searchQuery left in an old config is ignored: it was a
  // per-machine copy of the tool list and silently missed every tool added later.
  if (cfg.gmail.searchQuery) {
    console.error(`⚠ config の gmail.searchQuery は使わなくなったので無視します（tools.json から組み立てる）。${args.config} から消してください。期間を変えるなら gmail.newerThanDays。`);
  }
  let msgs;
  if (args.only) {
    msgs = [{ id: args.only }];
  } else {
    const query = searchQuery(cfg);
    msgs = await gmail.searchMessages(query, 25);
    if (args.verbose) console.error(`query: ${query}\ninbox hits: ${msgs.length}`);
  }

  // Own addresses for the addressee gate. If they cannot be read, only config.addressee and the
  // salutation can prove the mail is for the user, i.e. the gate gets stricter, never looser.
  const self = await gmail.ownAddresses().catch((e) => {
    console.error(`⚠ 自分の送信アドレスを読めません（config.addressee と宛名だけで本人宛かを判定）: ${e.message}`);
    return [];
  });

  let handled = 0;
  for (const { id } of msgs) {
    if (processed.has(id)) {
      if (args.only) console.error(`処理済みの記録（state.jsonl）にあるので何もしません: ${id}`);
      continue;
    }
    const mail = parseMessage(await gmail.getMessage(id));
    const c = classify(mail, cfg, { self, addressed: args.addressed });

    if (c.excluded) {
      skips.push(c.excludeReason);
      flog({ event: 'skip', id, subject: mail.subject, reason: c.excludeReason });
      if (!dryRun) markProcessed(statePath, id, { skipped: c.excludeReason });
      continue;
    }
    if (c.notAddressed) {
      // Not marked as processed: the user may still decide to answer it (--only <id> --addressed).
      skips.push(`${mail.subject}：${c.reason}`);
      flog({ event: 'skip', id, subject: mail.subject, tool: c.tool, reason: c.reason });
      continue;
    }
    if (!c.matched) {
      if (args.verbose) console.error(`skip (${mail.subject}): ${c.reason}`);
      flog({ event: 'skip', id, subject: mail.subject, reason: c.reason });
      if (!dryRun) markProcessed(statePath, id, { skipped: c.reason });
      continue;
    }

    // --- 3-6) process one poll ---
    try {
      const adapter = getAdapter(c.tool);
      // An adapter that talks to a public API (needsBrowser === false) gets page = null.
      const run = adapter.needsBrowser === false ? (fn) => fn(null) : (fn) => withBrowser(cfg.browser?.headless ?? true, fn);
      const result = await run(async (page) => {
        const { title, candidates } = await adapter.scrape(page, c.url);
        if (!candidates.length) return { title, candidates: [], empty: true };

        // --- 4) availability ---
        const { timeMin, timeMax } = boundingWindow(candidates);
        const freeBusyList = await calendar.freeBusy({
          calendarIds: cfg.calendar.calendarIds, timeMin, timeMax, timezone: cfg.calendar.timezone,
        });
        // Fallback: recover all-day absence events freeBusy misses due to transparency=transparent.
        const allDayEvents = await calendar.listAllDayEvents({
          calendarIds: cfg.calendar.calendarIds, timeMin, timeMax,
        });
        const busy = mergeAbsenceEvents(freeBusyList, allDayEvents, cfg.availability?.absenceKeywords);
        // Public holidays are not in freeBusy (holiday events are transparent), so judge them as ✕ 祝日.
        const holidayCal = cfg.calendar.holidayCalendarId ?? HOLIDAY_CALENDAR;
        const holidays = holidayCal
          ? holidayDates(await calendar.listAllDayEvents({ calendarIds: [holidayCal], timeMin, timeMax }).catch((e) => {
            console.error(`⚠ 祝日カレンダーを読めないため祝日を判定しません: ${e.message}`);
            return [];
          }))
          : [];
        const judgeCfg = { ...cfg, availability: { ...cfg.availability, holidays } };
        const decisions = candidates.map((cand) => ({
          candidate: cand,
          ...judge(cand, busy, judgeCfg, { supportsTriangle: adapter.supportsTriangle }),
        }));

        // --- 5) answer ---
        const ans = await adapter.answer(page, c.url, {
          displayName: cfg.displayName,
          decisions,
          dryRun,
          editPassword: cfg.browser?.tontonEditPassword || '',
          busy,
          cfg: judgeCfg,
        });
        return { title, candidates, decisions, ans };
      });

      // Poll closed / stale link / not an answer page → soft-skip (don't retry forever).
      if (result.empty) {
        const reason = '候補日時が取得できず（掲示終了・締切・リンク切れ等）→スキップ';
        if (args.verbose) console.error(`skip (${mail.subject}): ${reason}`);
        flog({ event: 'skip', id, subject: mail.subject, tool: c.tool, reason });
        if (!dryRun) markProcessed(statePath, id, { skipped: reason });
        continue;
      }

      // --- 6) open editable URL for review ---
      let reviewOpened = false;
      if (!dryRun && cfg.browser?.openForReviewAfterSubmit && result.ans.reviewUrl) {
        reviewOpened = await openForReview(result.ans.reviewUrl);
      }

      // --- 7) relabel + mark read ---
      let relabeled = false;
      if (!dryRun && cfg.flags?.relabel && canRelabel) {
        // schedulingLabel が空ならラベルを付けず、受信トレイから外す（と既読化）だけにする。再検知を防ぐのは受信トレイから外すことなので、ラベルは無くてよい
        const addLabelIds = args.noLabel || !cfg.gmail.schedulingLabel ? [] : [await gmail.ensureLabel(cfg.gmail.schedulingLabel)];
        const remove = ['INBOX'];
        if (cfg.flags?.markRead) remove.push('UNREAD');
        await gmail.modifyMessage(id, { addLabelIds, removeLabelIds: remove });
        relabeled = true;
      }

      // --- summary ---
      // Prefer adapter-provided per-date marks (tonton derives them from the slots it
      // actually paints), so the log matches what was submitted; else use day judge.
      const dayMarks = result.ans.dayMarks || {};
      const rows = result.decisions.map((d) => {
        const dm = dayMarks[d.candidate.date];
        return { label: candidateLabel(d.candidate), mark: dm?.mark ?? d.mark, reason: dm?.reason ?? d.reason };
      });
      const outcome = [];
      if (dryRun) {
        outcome.push('DRY-RUN: 送信・ラベル移動・URLオープンは行っていません（判定のみ）。');
      } else {
        if (result.ans.submitted) outcome.push('送信完了。' + (reviewOpened ? '変更可能URLをブラウザで開きました。内容をご確認ください。' : ''));
        else if (result.ans.assisted) outcome.push(result.ans.note + (reviewOpened ? '（ブラウザを開きました）' : ''));
        outcome.push(relabeled ? `メールを "${cfg.gmail.schedulingLabel}" ラベルへ移動し既読化しました。`
                               : 'ラベル移動はスキップ（scope未付与 or 無効）。');
      }
      const block = printSummary({ tool: c.tool, subject: mail.subject, rows, outcome });
      flog({ event: 'processed', id, tool: c.tool, subject: mail.subject, dryRun,
        submitted: result.ans.submitted, relabeled, rows });

      if (!dryRun) markProcessed(statePath, id, { tool: c.tool, submitted: result.ans.submitted });
      handled++;
    } catch (e) {
      console.error(`ERROR processing ${mail.subject}: ${e.message}`);
      flog({ event: 'error', id, subject: mail.subject, error: e.message });
      // do not mark processed on error → retry next run
    }
  }

  if (skips.length) {
    process.stdout.write(`\n（スキップ: ${skips.join(' / ')}）\n`);
  }
  if (!handled && !skips.length && args.verbose) console.error('処理対象なし。');
}

main().catch((e) => { console.error(e); process.exit(1); });
