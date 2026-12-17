"""mail-autopilot の Gmail の層の受信の一覧（listUnmarked）を、Gmail API の偽物で検証する。"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

GMAIL = Path(__file__).resolve().parents[1] / 'skills/assistant/scripts/mail/gmail.mjs'

# 受信トレイ：m1（最も古い）〜m8（最も新しい）。list は新しい順に返す。
# m2 は印「秘書/済」、m3 は試運転で判断済み（skip）、m5 は使い手が送った通、m6 は下書き
SCRIPT = r"""
const MSGS = {};
for (let i = 1; i <= 8; i++) MSGS['m' + i] = { id: 'm' + i, threadId: 't' + i, internalDate: String(Date.UTC(2026, 11, i)), labelIds: ['INBOX'],
  payload: { headers: [{ name: 'From', value: i === 5 ? 'Me <me@example.org>' : `S${i} <s${i}@example.com>` }, { name: 'Subject', value: 'subj' + i }] } };
MSGS.m2.labelIds.push('L_DONE');
MSGS.m6.labelIds.push('DRAFT');
const got = [];
const lists = [];
globalThis.fetch = async (url) => {
  const u = new URL(url);
  const path = u.pathname.replace('/gmail/v1/users/me/', '');
  const ok = (data) => ({ ok: true, status: 200, json: async () => data });
  if (path === 'settings/sendAs') return ok({ sendAs: [{ sendAsEmail: 'Me@example.org' }] });
  if (path === 'labels') return ok({ labels: [{ id: 'L_DONE', name: '秘書/済' }, { id: 'L_OTHER', name: 'ほか' }] });
  if (path === 'messages') {
    const q = u.searchParams.get('q');
    const labelIds = u.searchParams.getAll('labelIds');
    lists.push({ q, labelIds });
    let ids = Object.keys(MSGS).reverse();
    if (q.includes('-from:me@example.org')) ids = ids.filter((id) => id !== 'm5');
    if (labelIds.length) ids = ids.filter((id) => labelIds.every((l) => MSGS[id].labelIds.includes(l)));
    return ok({ messages: ids.map((id) => ({ id })) });
  }
  const id = path.split('/')[1];
  got.push(id);
  return ok(MSGS[id]);
};
const { openGmail } = await import(process.env.GMAIL_MJS);
const g = await openGmail({ credential: 'cred.json', account: 'me@example.org', marks: { done: '秘書/済', ask: '秘書/確認' } });
const limit = Number(process.env.LIMIT);
const r = await g.listUnmarked({ sinceDays: 14, limit, skip: new Set(['m3']) });
console.log(JSON.stringify({ ids: r.map((x) => x.id), candidates: r.candidates, got, lists }));
"""


class ListUnmarked(unittest.TestCase):
    def run_list(self, limit):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'cred.json').write_text(json.dumps({'access_token': 'x', 'expiry_date': int(time.time() * 1000) + 3600_000}), encoding='utf-8')
            (root / 'assistant.json').write_text(json.dumps({'credentialDir': tmp}), encoding='utf-8')
            env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, ASSISTANT_INSTANCE=tmp, LIMIT=str(limit),
                       GMAIL_MJS=GMAIL.as_uri())
            res = subprocess.run(['node', '--input-type=module', '-e', SCRIPT], cwd=tmp, env=env,
                                 capture_output=True, encoding='utf-8')
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            return json.loads(res.stdout.strip().splitlines()[-1])

    def test_oldest_unmarked_first_without_fetching_marked_or_skipped(self):
        r = self.run_list(2)
        self.assertEqual(r['ids'], ['m1', 'm4'])
        for id in ('m2', 'm3', 'm5'):
            self.assertNotIn(id, r['got'])  # 印・skip・使い手の送信は見出しも取らない
        self.assertEqual(r['candidates'], 5)  # m1・m4・m6・m7・m8
        self.assertIn('-from:me@example.org', r['lists'][0]['q'])
        self.assertEqual([l['labelIds'] for l in r['lists'][1:]], [['L_DONE']])  # 無い印（秘書/確認）は問わない

    def test_drafts_dropped_and_all_returned_when_limit_is_large(self):
        r = self.run_list(20)
        self.assertEqual(r['ids'], ['m1', 'm4', 'm7', 'm8'])


if __name__ == '__main__':
    unittest.main()
