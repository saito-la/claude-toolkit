/** 文書の中の日付を読む。書き方は 2027/2/19 で、以前の 2027-02-19 も読む。扱うときは "2027-02-19" にそろえる */
export const toIso = (s) => s.split(/[-/]/).map((n) => n.padStart(2, '0')).join('-');

/** 文字列の最初の日付を "YYYY-MM-DD" で返す。無ければ undefined */
export const ymdIn = (text) => { const m = (text || '').match(/\d{4}-\d{2}-\d{2}|\d{4}\/\d{1,2}\/\d{1,2}/); return m ? toIso(m[0]) : undefined; };

/** "2027-02-19" → "2027/2/19"（文書に書くとき） */
export const slashDate = (ymd) => ymd.split('-').map(Number).join('/');
