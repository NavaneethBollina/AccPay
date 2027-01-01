// The screens. Everything shown is worked out here from what the server sends; every decision is made on the server.
import { render } from './render.js';

let app;
const A = 'Approved by the app';
const TONE = {
  ok: ['var(--chipOk)', 'var(--chipOkText)'],
  ready: ['var(--chipReady)', 'var(--chipReadyText)'],
  hold: ['var(--chipHold)', 'var(--chipHoldText)'],
  bad: ['var(--chipBad)', 'var(--chipBadText)'],
  no: ['var(--pick)', 'var(--ink)'],
};
const nextId = (orders) => `PO-${Math.max(1000, ...orders.map((o) => Number(o.id.slice(3)))) + 1}`;
const vendorOf = (o) => app.state.vendors.find((v) => v.name === o.vendor) || { email: '', phone: '', bank: '', tax: '', city: '' };
const usualOf = (v) => [v.cur || 'INR', v.usual || TAXES[v.cur || 'INR'][0]];
const onlyMsg = (t) => t.msg && !t.from && !t.pay && !t.tax && !t.name && !t.spoof;
// An invoice that isn't on any of our orders still needs a vendor and a currency to be shown.
const standIn = (x) => ({ id: '', vendor: x.vendor, cur: x.cur, date: '', terms: 'After delivery', lines: [], invoices: [], g: 'attention' });
// The checks for a file that never got as far as an order.
const unread = (why, i, o) => {
  const at = { file: 0, unread: 1, app: 1, other: 1, credit: 2, vendor: 3, order: 5 }[why] ?? 1,
    early = i.early || [],
    fine = [
      'It arrived safely.',
      `Invoice ${i.no}, total ${money(i.total, o.cur)}.`,
      `It is billed to ${i.buyer}.`,
      `${o.vendor} is an approved vendor.`,
      'No other invoice from this vendor looks the same.',
    ];
  const say =
    {
      vendor: `${o.vendor} isn’t in our vendor list.`,
      order: i.poSaid ? `It shows ${i.poSaid}, which isn’t one of their open orders.` : 'It shows no PO number, and nothing we ordered fits.',
      credit: 'This is a credit note, not a bill.',
    }[why] || i.why;
  const stop = i.blurry ? 1 : at,
    found = (k) => (early.find((t) => t.at === k) || {}).say;
  return {
    at: stop,
    lost: false,
    says: { off: foggy(i) || !early.length ? '' : (early.find((t) => t.at === 2) || early[0]).say, wrong: '' },
    lines: [],
    pairs: [],
    marks: [stop < at ? [] : why === 'vendor' ? ['vendor'] : why === 'order' ? ['po'] : [], 'hold'],
    checks: STAGES.map(([name], k) => ({
      name,
      state: k > stop ? 'skip' : k === stop || found(k) ? 'hold' : 'ok',
      say: k > stop ? 'Not checked, because of the problem above.' : k === stop ? found(k) || say : found(k) || fine[k],
    })),
  };
};
// The real pages of the file, with the parts being checked lit up on top.
const shotsOf = (i, lit, glow) =>
  !i.sha
    ? []
    : Array.from({ length: i.pages || 1 }, (_, k) => ({
        src: `/api/page/${i.sha}/${(i.page || 1) + k}.png`,
        name: `Page ${k + 1} of the invoice`,
        glows:
          k || !glow
            ? []
            : lit
                .filter((p) => i.boxes && i.boxes[p])
                .map((p) => {
                  const [l, t, w, h] = i.boxes[p].map((x) => `${(x * 100).toFixed(2)}%`);
                  return { l, t, w, h, bg: glow[0], line: glow[1] };
                }),
      }));
const num = (n) => Number(n).toLocaleString('en-IN');
const money = (n, c) => {
  const sign = { INR: '₹', USD: '$', EUR: '€', GBP: '£', JPY: '¥' }[c] || `${c} `,
    most = c === 'JPY' ? 0 : 2,
    x = Number(n.toFixed(most));
  return sign + x.toLocaleString(c === 'INR' ? 'en-IN' : 'en-US', { minimumFractionDigits: x % 1 ? 2 : 0, maximumFractionDigits: most });
};
const pct = (x) => Math.max(0, Math.min(100, x * 100)).toFixed(2) + '%';
const sum = (xs) => xs.reduce((a, b) => a + b, 0);
const net = (o) => sum(o.lines.map((l) => l.ordered * l.price));
const billed = (o) => sum(o.lines.map((l) => sum(l.inv.filter((i) => i[1] === 1).map((i) => i[0])) * l.price));
const goods = (o) => o.lines.filter((l) => !l.charge);
const due = (o) => goods(o).some((l) => l.received < l.ordered);
const GROUPS = {
  attention: ['Needs attention', 'var(--attention)', 'M12 6.5v7M12 17.4v.1', 'An invoice on these orders has a problem. Someone has to act before it can be paid.'],
  approve: [
    'Ready to approve',
    'var(--approve)',
    'M12 11.4a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4zM5.8 19c.7-3.1 3.1-4.7 6.2-4.7s5.5 1.6 6.2 4.7',
    'The checks passed. Asha or Meera has the final say on these.',
  ],
  waiting: ['Waiting', 'var(--idle)', 'M12 6.5v6l3.8 2.2', 'Nothing to do yet. These are waiting for a delivery or an invoice.'],
  done: ['Complete', 'var(--done)', 'M6.5 12.5l3.8 3.8L17.5 8.5', 'Everything ordered has been received and billed.'],
};
const rate = (t) => sum((t.match(/[0-9.]+/g) || []).map(Number)) / 100;
const val = (t) => Number(String(t).replace(/[, ]/g, '') || NaN);
const taken = (l) => sum(l.inv.filter((i) => i[1] === 1).map((i) => i[0]));
const asks = (l) => sum(l.inv.map((i) => i[0]));
const toDraft = (o, q) => o.lines.map((l, k) => ({ k, item: l.item, unit: l.unit, tx: l.tx, q: k === 0 && q ? q : num(l.ordered), p: String(l.price) }));
const PEOPLE = [
  ['asha', 'Asha Rao', 'Accounts payable'],
  ['meera', 'Meera Iyer', 'Accounts payable lead'],
  ['kiran', 'Kiran Das', 'Warehouse'],
  ['arjun', 'Arjun Shah', 'Operations manager'],
  ['admin', 'Admin', 'Testing only, can change anything'],
].map(([id, name, role]) => ({
  id,
  name,
  role,
  short:
    id === 'admin'
      ? 'A'
      : name
          .split(' ')
          .map((w) => w[0])
          .join(''),
  fbg: id === 'admin' ? 'var(--go)' : 'var(--ink)',
  ffg: id === 'admin' ? 'var(--goText)' : 'var(--surface)',
}));
const plain = (t) => t.toLowerCase().replace(/[^a-z0-9]/g, '');
const TAXES = {
  INR: ['CGST 9% + SGST 9%', 'CGST 2.5% + SGST 2.5%', 'CGST 20% + SGST 20%', 'IGST 18%', 'IGST 5%', 'IGST 40%', 'No tax'],
  USD: ['No tax'],
  EUR: ['VAT 19%', 'VAT 7%', 'VAT 20%', 'VAT 21%', 'VAT 22%', 'VAT 23%', 'VAT 25.5%', 'VAT 10%', 'VAT 9%', 'VAT 5.5%', 'No tax'],
  GBP: ['VAT 20%', 'VAT 5%', 'No tax'],
  AED: ['VAT 5%', 'No tax'],
  SGD: ['GST 9%', 'No tax'],
  AUD: ['GST 10%', 'No tax'],
  CAD: ['GST 5%', 'HST 13%', 'HST 14%', 'HST 15%', 'GST 5% + PST 7%', 'GST 5% + PST 6%', 'GST 5% + QST 9.975%', 'No tax'],
  CHF: ['VAT 8.1%', 'VAT 3.8%', 'VAT 2.6%', 'No tax'],
  JPY: ['Consumption tax 10%', 'No tax'],
};
const taxOf = (l) => (l.tx === 'other' ? `${l.tn.trim() || 'Tax'} ${val(l.tr) > 0 ? val(l.tr) : 0}%` : l.tx);
const blank = (k, tx, tn, tr) => ({ k, item: '', kind: 'goods', q: '', unit: 'pc', p: '', tx: tx || 'No tax', tn: tn || '', tr: tr || '' });
const RANK = { attention: 1, approve: 2, waiting: 3, done: 4 };
const units = (n, u) => {
  const w = u === 'pc' ? 'piece' : u;
  return `${num(n)} ${/^(piece|month|trip|seat|roll|day|hour|box|visit|licence)$/.test(w) && n !== 1 ? (w === 'box' ? 'boxes' : w + 's') : w}`;
};
const missing = (l) => {
  const n = l.ordered - l.received,
    all = n === l.ordered;
  return `${all ? units(n, l.unit) : `${num(n)} of ${units(l.ordered, l.unit)}`} ${l.kind === 'service' ? (n === 1 ? 'isn’t done yet' : 'aren’t done yet') : n === 1 ? 'hasn’t arrived' : 'haven’t arrived'}`;
};
const late = (o) => o.terms === 'After delivery';
const heldFor = (o, l) => (!o.bad && !o.dup && o.g === 'waiting' && late(o) && asks(l) > l.received ? o.invoices.find((i) => i.tone === 'hold') : null);
const mayRecord = (who, l) => who === 'admin' || who === (l.kind === 'service' ? 'arjun' : 'kiran');
const look = (o) => ({
  icon: GROUPS[o.g][2],
  color: o.bad ? 'var(--fraud)' : GROUPS[o.g][1],
  label: o.bad ? 'Possible fraud' : o.g !== 'waiting' ? GROUPS[o.g][0] : due(o) ? 'Waiting for delivery' : 'Waiting for invoice',
});
const lineState = (l, o) => {
  const extra = asks(l) - l.ordered,
    left = l.ordered - taken(l);
  if ((extra > 0 || (!l.charge && late(o) && asks(l) > l.received)) && l.inv.every((i) => i[1] === 1))
    return { state: extra > 0 ? `${num(extra)} extra, approved as an exception` : `${num(asks(l) - l.received)} approved before arriving`, stateColor: 'var(--attention)' };
  if (extra > 0) return { state: `${num(extra)} more than we ordered`, stateColor: 'var(--fraud)' };
  if (!l.charge && o.terms === 'After delivery' && asks(l) > l.received) return { state: `Waiting for ${num(asks(l) - l.received)}`, stateColor: 'var(--attention)' };
  if (!l.charge && l.received > l.ordered) return { state: `${num(l.received - l.ordered)} more arrived than ordered`, stateColor: 'var(--attention)' };
  return left > 0 ? { state: `${num(left)} left to bill`, stateColor: 'var(--soft)' } : { state: 'Fully billed', stateColor: 'var(--done)' };
};
const STAGES = [
  ['File', 'Opening the file'],
  ['AI reading', 'Reading every line'],
  ['Totals and dates', 'Do the sums add up?'],
  ['Vendor', 'Is this really our vendor?'],
  ['Duplicates', 'Have we seen this invoice before?'],
  ['Order', 'Does it match what we ordered?'],
  ['Delivery', 'Has it arrived?'],
];
const LIGHT = [
  ['sender'],
  ['vendor', 'buyer', 'number', 'date', 'po', 'lines', 'sums', 'bank'],
  ['buyer', 'lines', 'sums'],
  ['sender', 'vendor', 'bank'],
  ['number', 'date', 'sums'],
  ['po', 'lines'],
  ['lines'],
];
const PLACES = ['sender', 'vendor', 'buyer', 'number', 'date', 'po', 'lines', 'sums', 'bank'];
const GLOW = { live: ['#dfe9fd', 'inset 0 0 0 2px #1857d6'], hold: ['#ffeec7', 'inset 0 0 0 2px #a85a00'], bad: ['#fde0dc', 'inset 0 0 0 2px #b3281e'] };
const CROSS = 'M7.5 7.5l9 9M16.5 7.5l-9 9';
const openTone = (i) => i.tone === 'hold' || i.tone === 'ready' || i.tone === 'bad';
// Held because of the picture itself. A clear picture billed to somebody else isn't.
const foggy = (i) => i.blurry && (i.unclear || !(i.early || []).some((t) => t.at === 2));
const nobody = (o) => o.vendor === 'Unknown vendor';
const nick = (o) => (nobody(o) ? 'the sender' : o.vendor.split(' ')[0]);
const IGROUPS = {
  attention: ['Needs attention', 'These invoices have a problem. Someone has to act before they can be paid.'],
  approve: ['Ready to approve', 'All the checks passed. Asha or Meera has the final say on these.'],
  waiting: ['Waiting', 'Nothing to do yet. These are waiting for a delivery.'],
  done: ['Approved', 'Approved by the app or by a person.'],
  no: ['Rejected', 'These won’t be paid. The reason is kept with each one.'],
};
const groupOf = (label) =>
  label === 'Approved' ? 'done' : label === 'Rejected' ? 'no' : label === 'Ready to approve' ? 'approve' : label.startsWith('Waiting') ? 'waiting' : 'attention';
const SYM = {
  bars: 'M4 7h16M4 12h16M4 17h16',
  home: 'M3.5 11.5L12 4l8.5 7.5M6 9.8V20h12V9.8M10 20v-5.5h4V20',
  invoice: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6',
  inbox: 'M4 13l2.6-8h10.8L20 13v6H4zM4 13h4.6l1.4 2.6h4l1.4-2.6H20',
  order: 'M9 4.5H6V21h12V4.5h-3M9 3h6v4H9zM9 12h6M9 16h4',
  truck: 'M2.5 6h11v10.5h-11zM13.5 10h4l3.5 3.5v3h-7.5M7 19.2a1.9 1.9 0 1 0 0-3.8 1.9 1.9 0 0 0 0 3.8zM17 19.2a1.9 1.9 0 1 0 0-3.8 1.9 1.9 0 0 0 0 3.8z',
  shop: 'M4 10v10h16V10M3 9.5l2-5.5h14l2 5.5a3 3 0 0 1-6 0 3 3 0 0 1-6 0 3 3 0 0 1-6 0zM10 20v-5h4v5',
  guard: 'M12 3l7.5 3v5.5c0 4.6-3 7.9-7.5 9.5-4.5-1.6-7.5-4.9-7.5-9.5V6zM12 8v4.5M12 15.8v.1',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM16 16l4.5 4.5',
  plus: 'M12 5v14M5 12h14',
  back: 'M15 5l-7 7 7 7',
  next: 'M9 5l7 7-7 7',
  down: 'M6 9l6 6 6-6',
  upload: 'M12 15.5V4M7.5 8.5L12 4l4.5 4.5M4 15v5h16v-5',
  download: 'M12 4v11.5M7.5 11L12 15.5 16.5 11M4 16v4h16v-4',
  money: 'M3 6h18v12H3zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6.2 9v.1M17.8 15v.1',
  check: 'M5 12.5l4.6 4.6L19 7.5',
  cross: 'M6 6l12 12M18 6L6 18',
  phone: 'M5 4h4l1.6 4.6-2.3 1.7a12 12 0 0 0 5.4 5.4l1.7-2.3L20 15v4a1.6 1.6 0 0 1-1.7 1.6C10.500 20 4 13.500 3.400 5.700A1.600 1.600 0 0 1 5 4z',
  mail: 'M3 6h18v12.500H3zM3.500 6.500L12 13l8.500-6.500',
  edit: 'M4 20l1-4.500L16.500 4 20 7.500 8.500 19zM14 6.500l3.500 3.500',
  undo: 'M8.500 5L4 9.500 8.500 14M4.500 9.500H14a5.500 5.500 0 0 1 0 11h-3',
  play: 'M7 4.500l12 7.500-12 7.500z',
  gear: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 9.200a2.200 2.200 0 1 0 0-4.400 2.200 2.200 0 0 0 0 4.400zM9 19.200a2.200 2.200 0 1 0 0-4.400 2.200 2.200 0 0 0 0 4.400z',
  log: 'M12 21a9 9 0 1 0-8.700-6.700M3 9.500v5h5M12 7.500V12l3 2',
  out: 'M14 4h5v16h-5M4 12h10.500M10.500 7.500L15 12l-4.500 4.500',
  copy: 'M8.500 8.500H20V20H8.500zM15.500 8.500V4H4v11.500h4.500',
  ban: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM5.700 5.700l12.600 12.600',
  bank: 'M3.500 9.500L12 4l8.500 5.500zM5.500 10v7M10 10v7M14 10v7M18.500 10v7M3.500 20h17',
  more: 'M5.500 12v.1M12 12v.1M18.500 12v.1',
  eye: 'M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  sum: 'M17.500 7V4.500H6.500L13 12l-6.500 7.500h11V17',
  shield: 'M12 3l7.500 3v5.500c0 4.600-3 7.900-7.500 9.500-4.500-1.600-7.500-4.900-7.500-9.500V6zM8.500 12l2.500 2.500 4.500-5',
  price: 'M4 4h8l8.500 8.500-8 8L4 12zM8.200 8.200v.1',
  qty: 'M4 8l8-4.500L20 8v8.500L12 21l-8-4.500zM4 8l8 4.500L20 8M12 12.500V21',
  msg: 'M4 5h16v11.500h-9L6.500 20v-3.500H4z',
  cal: 'M4 6h16v14.500H4zM4 10.500h16M8.500 3.500v4M15.500 3.500v4',
  person: 'M12 11.500a3.700 3.700 0 1 0 0-7.400 3.700 3.700 0 0 0 0 7.400zM4.500 20.500c.8-4 3.700-6 7.500-6s6.700 2 7.500 6',
  lock: 'M6 11h12v9.500H6zM8.500 11V8a3.500 3.500 0 0 1 7 0v3',
  flag: 'M5.500 21V4M5.500 5h12l-2.500 4 2.500 4h-12',
};
const SHORT = ['File', 'AI reading', 'Totals and dates', 'Vendor', 'Duplicates', 'Order', 'Delivery'],
  STEPSYM = ['mail', 'eye', 'sum', 'shield', 'copy', 'order', 'truck'];
// One symbol per action, chosen by what the button says, so the same action always looks the same.
const symOf = (t) =>
  SYM[
    /^Approve|^Save|^Confirm|^Yes|^Mark/.test(t)
      ? 'check'
      : /^(Reject|Withdraw)/.test(t)
        ? 'cross'
        : /^Call/.test(t)
          ? 'phone'
          : /^Ask|email|^Check inbox/i.test(t)
            ? 'mail'
            : /^(Correct|Check AI)|^Edit/.test(t)
              ? 'edit'
              : /^Undo/.test(t)
                ? 'undo'
                : /^Use/.test(t)
                  ? 'order'
                  : /bank/i.test(t)
                    ? 'bank'
                    : /^(Block|Unblock)/.test(t)
                      ? 'ban'
                      : /^(They did|It.s)/.test(t)
                        ? 'check'
                        : /pending goods/.test(t)
                          ? 'truck'
                          : /^Copy/.test(t)
                            ? 'copy'
                            : /^Open/.test(t)
                              ? 'invoice'
                              : 'x'
  ];
const UP = 'M6 15l6-6 6 6';
const dress = (list) => (list || []).map((a) => ({ ...a, sym: symOf(a.label) }));
// The same four tabs on every list.
const TABS = {
  todo: ['To do', 'var(--attention)', 'M12 6.5v7M12 17.4v.1', ['attention', 'approve']],
  waiting: ['Waiting', 'var(--idle)', 'M12 6.5v6l3.8 2.2', ['waiting']],
  done: ['Done', 'var(--done)', 'M6.5 12.5l3.8 3.8L17.5 8.5', ['done', 'no']],
  all: ['All', '', '', ['attention', 'approve', 'waiting', 'done', 'no']],
};
const tabFor = (f) => (TABS[f] ? f : Object.keys(TABS).find((k) => TABS[k][3].includes(f)) || 'todo');
const tabsOf = (list, group, on, pick) =>
  Object.entries(TABS).map(([k, x]) => ({
    label: x[0],
    color: x[1],
    icon: x[2],
    count: list.filter((r) => x[3].includes(group(r))).length,
    on: k === on,
    pick: () => pick(k),
  }));
const btnOf = (label, go, main) => ({ label, go, bg: main ? 'var(--go)' : 'var(--surface)', fg: main ? 'var(--goText)' : 'var(--ink)', edge: main ? 'var(--go)' : 'var(--field)' });
const bags = (list) => {
  const m = {};
  list.forEach(([c, n]) => {
    m[c] = (m[c] || 0) + n;
  });
  return Object.entries(m)
    .filter(([, n]) => n > 0)
    .map(([c, n]) => money(n, c))
    .join(' + ');
};
const newForm = () => ({ vendor: '', cur: 'INR', terms: 'After delivery', pct: '30', lines: [blank(0, 'CGST 9% + SGST 9%')] });
// Follows the device's light or dark setting until someone uses the switch.
const firstTheme = () => {
  try {
    const t = localStorage.getItem('theme');
    if (t) return t;
  } catch (e) {
    /* private window */
  }
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
};
const firstMenu = () => {
  try {
    return localStorage.getItem('menu') === 'collapsed';
  } catch (e) {
    return false;
  }
};
// What the message at the bottom says after an action.
const DONE = {
  decide: (b) => ({ approve: 'Approved', reject: 'Rejected', confirm: 'Confirmed by phone' })[b.to],
  undo: () => 'Decision undone',
  place: () => 'PO confirmed',
  'same-item': () => 'Item confirmed',
  asked: () => 'Marked as sent',
  fix: () => 'AI reading saved',
  change: () => 'Invoice edited',
  order: () => 'PO created',
  'order-edit': () => 'PO edited',
  vendor: (b) => ({ bank: 'Bank change requested', confirm: 'Bank change confirmed', refuse: 'Bank change rejected', block: 'Vendor updated', edit: 'Vendor edited' })[b.do],
  'vendor-add': () => 'Vendor added',
};

class App {
  state = {
    toast: '',
    slim: firstMenu(),
    homeMore: false,
    steps: false,
    moreActs: false,
    allCur: false,
    mailMore: false,
    ready: false,
    v: 0,
    view: 'signin',
    open: '',
    inv: '',
    job: null,
    ven: '',
    tab: 'due',
    filter: 'todo',
    query: '',
    lf: 'all',
    run: null,
    act: '',
    actWhy: '',
    fix: null,
    change: null,
    from: '',
    heard: '',
    note: '',
    error: '',
    busy: false,
    copied: false,
    over: false,
    us: '',
    fresh: '',
    sure: false,
    vAct: '',
    vf: {},
    sd: null,
    moves: null,
    su: '',
    sp: '',
    rec: null,
    told: null,
    menu: false,
    form: null,
    draft: null,
    theme: firstTheme(),
    who: 'asha',
    locked: false,
    demo: false,
    today: '',
    company: { name: '' },
    orders: [],
    strays: [],
    loose: [],
    vendors: [],
    receipts: [],
    rules: { auto: true, limits: {}, diff: {} },
    lists: [],
    mail: [],
    jobs: [],
    log: [],
    samples: [],
    inbox: { on: false },
  };
  set(k, key, v) {
    this.setState({ error: '', draft: this.state.draft.map((d) => (d.k === k ? { ...d, [key]: v } : d)) });
  }
  put(patch) {
    this.setState({ error: '', form: { ...this.state.form, ...patch } });
  }
  line(k, patch) {
    this.put({ lines: this.state.form.lines.map((l) => (l.k === k ? { ...l, ...patch } : l)) });
  }
  create() {
    const { vendor, cur, terms, pct: share, lines } = this.state.form;
    this.send('order', { vendor, cur, terms, pct: share, lines }, (got) => ({ form: null, filter: 'todo', query: '', open: got.id, fresh: got.id }));
  }
  visit(view, more) {
    clearTimeout(this.timer);
    this.setState({
      view,
      open: '',
      inv: '',
      run: null,
      act: '',
      from: '',
      job: null,
      heard: '',
      fix: null,
      change: null,
      sure: false,
      us: '',
      moves: null,
      lf: 'all',
      draft: null,
      form: null,
      rec: null,
      told: null,
      note: '',
      error: '',
      query: '',
      toast: '',
      steps: false,
      moreActs: false,
      filter: 'todo',
      tab: 'due',
      menu: false,
      ven: '',
      vAct: '',
      vf: {},
      sd: null,
      ...more,
    });
  }
  seeInv(no) {
    this.visit('invoice', { inv: no, from: 'invoices' });
  }
  undo(why) {
    this.send('undo', { no: this.state.inv, why }, { act: '', actWhy: '' });
  }
  // ---- Vendors
  setVendor(name, body) {
    this.send('vendor', { name, ...body }, { vAct: '', vf: {} });
  }
  vendorsPage() {
    const { view, ven, vAct, vf, vendors, orders, who, query } = this.state;
    if (view !== 'vendors') return {};
    const pay = ['asha', 'meera'].includes(who),
      boss = who === 'admin',
      q = plain(query),
      me = PEOPLE.find((u) => u.id === who).name,
      WARN = GROUPS.attention,
      look3 = (v) =>
        v.blocked
          ? { label: 'Blocked', color: 'var(--fraud)', icon: CROSS }
          : v.pending
            ? { label: 'Bank change to confirm', color: WARN[1], icon: WARN[2] }
            : { label: 'Active', color: 'var(--done)', icon: GROUPS.done[2] };
    const at = (key) => (e) => this.setState({ error: '', vf: { ...vf, [key]: e.target.value } }),
      open = (k, start) => () => this.setState({ vAct: k, vf: start || {}, error: '' }),
      stop = btnOf('Cancel', () => this.setState({ vAct: '', vf: {}, error: '' })),
      tail = (b) => `Account ending ${b.replace(/ /g, '').slice(-4)}`,
      canAdd = boss || who === 'arjun',
      field = (label, key) => ({ label, value: vf[key] || '', set: at(key) }),
      ask = [
        field('Company name', 'name'),
        field('City and country', 'city'),
        field('Currency, such as INR', 'cur'),
        field('Email', 'email'),
        field('Phone', 'phone'),
        field('Bank account', 'bank'),
        field('Tax ID, if they have one', 'tax'),
      ];
    const base = { canAdd, toAdd: open('add', { cur: 'INR' }), all: () => this.visit('vendors') };
    if (vAct === 'add' && canAdd)
      return { ...base, adding: true, fields: ask, formActs: [btnOf('Add vendor', () => this.send('vendor-add', vf, (got) => ({ vAct: '', vf: {}, ven: got.name })), true), stop] };
    const v = vendors.find((x) => x.name === ven);
    if (!v) {
      const rows = vendors
        .filter((x) => !q || plain(x.name + x.city + x.tax + x.email).includes(q))
        .map((x) => {
          const mine = orders.filter((o) => o.vendor === x.name);
          return {
            ...x,
            ...look3(x),
            pay: tail(x.bank),
            orders: mine.length || 'None',
            sum: bags(mine.flatMap((o) => o.invoices.filter((i) => i.tone === 'ok').map((i) => [o.cur, i.total]))) || '–',
            open: () => this.visit('vendors', { ven: x.name }),
          };
        })
        .sort((a, b) => (a.label === 'Active') - (b.label === 'Active') || a.name.localeCompare(b.name));
      return { ...base, list: true, rows, none: !rows.length };
    }
    const mine = orders.filter((o) => o.vendor === v.name),
      name = v.name.split(' ')[0],
      waits = v.pending && v.pending.by === me,
      other = v.pending && (v.pending.by === 'Asha Rao' ? 'Meera' : 'Asha');
    const acts = boss
      ? [
          btnOf('Edit vendor', open('edit', { email: v.email, phone: v.phone, bank: v.bank, tax: v.tax }), true),
          btnOf(v.blocked ? 'Unblock vendor' : 'Block vendor', open('block')),
        ]
      : pay
        ? [
            ...(v.pending && !waits
              ? [btnOf('Confirm bank change', () => this.setVendor(v.name, { do: 'confirm' }), true), btnOf('Reject bank change', () => this.setVendor(v.name, { do: 'refuse' }))]
              : v.pending
                ? [btnOf('Withdraw bank change', () => this.setVendor(v.name, { do: 'refuse' }))]
                : [btnOf('Change bank account', open('bank'))]),
            btnOf(v.blocked ? 'Unblock vendor' : 'Block vendor', open('block')),
          ]
        : who === 'arjun' && !v.blocked
          ? [btnOf('Create new purchase order', () => this.orderFor(v), true)]
          : [];
    if (boss && !v.blocked) acts.push(btnOf('Create new purchase order', () => this.orderFor(v)));
    const forms = {
      bank: {
        formTitle: 'Change the bank account',
        formText: `The other approver has to call ${name} on ${v.phone} and confirm before it takes effect. Until then, payments keep going to the current account.`,
        fields: [field('New bank account', 'bank')],
        formActs: [btnOf('Request bank change', () => this.setVendor(v.name, { do: 'bank', bank: vf.bank }), true), stop],
      },
      block: {
        formTitle: v.blocked ? `Unblock ${name}` : `Block ${name}`,
        formText: v.blocked
          ? 'Their invoices are checked again straight away.'
          : 'Nothing more is paid to them. Approved invoices that haven’t been sent for payment go back on hold.',
        fields: [field('Reason', 'why')],
        formActs: [btnOf(v.blocked ? 'Unblock vendor' : 'Block vendor', () => this.setVendor(v.name, { do: 'block', why: vf.why }), true), stop],
      },
      edit: {
        formTitle: 'Edit vendor, for testing',
        formText: 'Every invoice from this vendor is checked again, as if the record had always said this.',
        fields: [field('Email', 'email'), field('Phone', 'phone'), field('Bank account', 'bank'), field('Tax ID', 'tax')],
        formActs: [btnOf('Save and recheck', () => this.setVendor(v.name, { do: 'edit', email: vf.email, phone: vf.phone, bank: vf.bank, tax: vf.tax }), true), stop],
      },
    };
    const form = forms[vAct] && ((boss && vAct !== 'bank') || (pay && vAct !== 'edit' && !(vAct === 'bank' && v.pending))) ? forms[vAct] : null,
      s2 = v.blocked
        ? { t: 'Nothing can be paid to this vendor', n: `Reason: ${v.blocked}.` }
        : v.pending
          ? {
              t: `${v.pending.by} asked to change the bank account`,
              n: `New account: ${v.pending.bank}. ${waits ? `${other} has to call ${v.phone} and confirm it.` : pay ? `Call ${name} on ${v.phone}, the number in our record. Don’t use a number from an email.` : `${other} has to confirm it by phone.`}`,
            }
          : { t: 'Invoices from this vendor can be paid', n: 'Only when the sender, tax ID and bank account match the record below.' };
    return {
      ...base,
      one: true,
      name: v.name,
      city: v.city,
      ...look3(v),
      ...s2,
      acts,
      hasActs: !form && acts.length > 0,
      form: !!form,
      ...(form || {}),
      facts: [
        { k: 'Email', v: v.email },
        { k: 'Phone', v: v.phone },
        { k: 'Bank account', v: v.bank },
        { k: 'Tax ID', v: v.tax || 'None' },
      ],
      noOrders: !mine.length,
      orders: mine.map((o) => ({ id: o.id, t: o.t, value: money(net(o), o.cur), ...look(o), go: () => this.visit('orders', { open: o.id }) })),
    };
  }
  orderFor(v) {
    const known = usualOf(v),
      f = newForm();
    this.visit('orders', { form: { ...f, vendor: v.name, cur: known[0], lines: f.lines.map((l) => ({ ...l, tx: known[1] })) } });
  }
  // ---- Home, settings, log and sign-in
  homePage() {
    const { view, who, orders, strays, loose, log } = this.state;
    if (view !== 'home') return {};
    const me = PEOPLE.find((u) => u.id === who),
      all = [
        ...loose.map((x) => ({ i: x.i, o: standIn(x) })),
        ...strays.map((x) => ({ i: x.i, o: orders.find((y) => y.id === x.po) })),
        ...orders.flatMap((o) => o.invoices.map((i) => ({ i, o }))),
      ].map((x) => ({ ...x, p: this.invoicePage(x.i.no) })),
      marks = { attention: GROUPS.attention, approve: GROUPS.approve, waiting: GROUPS.waiting, done: GROUPS.done, no: ['', 'var(--field)', CROSS] };
    const groups = Object.keys(IGROUPS).map((k) => {
      const mine = all.filter((x) => x.p.group === k);
      return {
        k,
        label: IGROUPS[k][0],
        count: mine.length,
        color: marks[k][1],
        icon: marks[k][2],
        sum: bags(mine.map((x) => [x.o.cur, x.i.total])) || 'Nothing',
        go: () => this.visit('invoices', { filter: k }),
      };
    });
    const pays = ['asha', 'meera', 'admin'].includes(who),
      due = orders
        .flatMap((o) => o.lines.map((l, n) => ({ o, l, n })))
        .filter(({ l }) => !l.charge && l.received < l.ordered && mayRecord(who, l))
        .map((x) => ({ ...x, inv: heldFor(x.o, x.l) }))
        .sort((a, b) => !!b.inv - !!a.inv);
    const need = pays
      ? all
          .filter((x) => x.p.group === 'attention' || x.p.group === 'approve')
          .sort((a, b) => (b.i.tone === 'bad') - (a.i.tone === 'bad') || (a.p.group === 'approve') - (b.p.group === 'approve') || b.i.total - a.i.total)
          .map((x) => ({
            label: x.p.label,
            color: x.p.color,
            icon: x.p.icon,
            t: x.p.t,
            about: `${x.o.vendor}, ${x.i.no}`,
            amount: x.p.total,
            button: x.p.group === 'approve' ? 'Open invoice' : 'Open invoice',
            aria: `Open ${x.i.no}`,
            go: () => this.seeInv(x.i.no),
          }))
      : due.map(({ o, l, n, inv }) => ({
          label: inv ? 'Invoice waiting' : 'Pending',
          color: inv ? 'var(--attention)' : 'var(--idle)',
          icon: inv ? GROUPS.attention[2] : GROUPS.waiting[2],
          t: `${l.item}: ${missing(l)}`,
          about: inv ? `Holding up a ${money(inv.total, o.cur)} invoice, ${o.id}` : `${o.vendor}, ${o.id}`,
          amount: '',
          button: l.kind === 'service' ? 'Record service' : 'Record goods',
          aria: `${l.item}, ${o.id}`,
          go: () => this.visit('received', { rec: { po: o.id, n, q: String(l.ordered - l.received), why: '' } }),
        }));
    const found = { fraud: [], twin: [], over: [] };
    all.forEach(({ o, i }) => {
      if (i.tone === 'ok' || i.tone === 'ready') return;
      const x = i.x;
      if (!x) return;
      if (x.fake) found.fraud.push([o.cur, i.total]);
      else if (x.twin) found.twin.push([o.cur, i.total]);
      else if (x.wrong) found.over.push([o.cur, x.tooMuch]);
    });
    const alone = all.filter((x) => x.i.status === A).length,
      n = need.length,
      first = me.name.split(' ')[0];
    return {
      show: true,
      hello: who === 'admin' ? 'Hello' : `Hello, ${first}`,
      sub: pays
        ? n
          ? `${n} ${n === 1 ? 'invoice needs' : 'invoices need'} ${who === 'admin' ? 'a' : 'your'} review.${n > 1 ? ' Start with the most urgent.' : ''}`
          : 'Nothing needs your review right now.'
        : n
          ? `${n} ${n === 1 ? 'item is' : 'items are'} waiting for you.`
          : 'Nothing is waiting for you.',
      groups,
      top: need[0],
      after: need.slice(1, 6),
      alone1: n < 2,
      more: this.state.homeMore,
      arrow: this.state.homeMore ? UP : SYM.down,
      flip: () => this.setState({ homeMore: !this.state.homeMore }),
      clear: n ? '' : 'You’re all caught up.',
      caught: [
        ['Possible fraud', found.fraud],
        ['Duplicate invoice', found.twin],
        ['Charged too much, before tax', found.over],
      ].map(([label, x]) => ({ label, sum: bags(x) || 'None' })),
      alone: `The app approved ${alone} of ${all.length} invoices by itself.`,
      latest: log.filter((l) => l.what !== 'signed in').slice(0, 4),
      toLog: () => this.visit('log'),
    };
  }
  settingsPage() {
    const { view, who, rules, sd, note } = this.state;
    if (view !== 'settings') return {};
    const canReset = this.state.demo && ['admin', 'asha', 'meera'].includes(who),
      fig = (n, c) => n.toLocaleString(c === 'INR' ? 'en-IN' : 'en-US'),
      now = rules,
      can = who === 'meera' || who === 'admin',
      all = Object.keys(TAXES),
      text = (r) => ({
        auto: r.auto,
        limits: Object.fromEntries(all.map((c) => [c, r.limits[c] === undefined ? '' : fig(r.limits[c], c)])),
        diff: Object.fromEntries(all.map((c) => [c, r.diff[c] ? fig(r.diff[c], c) : ''])),
      }),
      d = sd || text(now),
      put = (patch) => this.setState({ error: '', note: '', sd: { ...d, ...patch }, moves: null }, () => this.foresee()),
      clean = (x) =>
        Object.fromEntries(
          Object.entries(x)
            .filter(([, v]) => v.trim())
            .map(([k, v]) => [k, val(v)]),
        ),
      next = { auto: d.auto, limits: clean(d.limits), diff: clean(d.diff) },
      wrong = [...Object.values(next.limits), ...Object.values(next.diff)].some((v) => !(v >= 0)),
      changed = JSON.stringify(text(now)) !== JSON.stringify(d);
    const said = { ok: 'would be approved by the app', ready: 'would need a person', hold: 'would go on hold', bad: 'would be held as possible fraud' },
      moves = (this.state.moves || []).map((x) => ({ no: x.no, t: said[x.to] })),
      box = this.state.inbox;
    return {
      show: true,
      can,
      canReset,
      resetError: this.state.sure ? this.state.error : '',
      resetActs: this.state.sure
        ? [
            btnOf('Yes, reset demo', () => this.send('reset', {}, { sure: false, sd: null, note: 'The demo is back to the start.' }), true),
            btnOf('Cancel', () => this.setState({ sure: false, error: '' })),
          ]
        : [btnOf('Reset demo', () => this.setState({ sure: true, error: '' }))],
      view: !can,
      note,
      mailLabel: box.on ? (box.error ? 'Needs attention' : 'Connected') : 'Not connected',
      mailColor: box.on ? (box.error ? 'var(--attention)' : 'var(--done)') : 'var(--idle)',
      mailIcon: box.on ? (box.error ? GROUPS.attention[2] : GROUPS.done[2]) : 'M7.5 12h9',
      mailText: box.on ? box.error || `The app checks ${box.address} every 20 seconds.` : 'Invoices can only be uploaded for now.',
      sub: can ? 'Each change is recorded under your name, and waiting invoices are checked again.' : 'Only Meera can change these. You can see how the app decides.',
      auto: d.auto,
      flip: () => can && put({ auto: !d.auto }),
      dim: can ? 1 : 0.65,
      track: d.auto ? 'var(--done)' : 'var(--field)',
      knob: d.auto ? '30px' : '4px',
      rows: all.map((c) => ({
        cur: c,
        limit: d.limits[c],
        diff: d.diff[c],
        a: `${c}, approve up to`,
        b: `${c}, difference allowed`,
        limitText: d.limits[c] ? money(val(d.limits[c]), c) : 'Always a person',
        diffText: d.diff[c] ? money(val(d.diff[c]), c) : 'None',
        setLimit: (e) => put({ limits: { ...d.limits, [c]: e.target.value } }),
        setDiff: (e) => put({ diff: { ...d.diff, [c]: e.target.value } }),
      })),
      effect: !changed
        ? 'Change something to see which invoices it affects.'
        : wrong
          ? 'Every amount must be a number.'
          : !this.state.moves
            ? 'Checking…'
            : moves.length
              ? `${moves.length} ${moves.length === 1 ? 'invoice' : 'invoices'} would move. Decisions already made stay.`
              : 'No invoice here would move. New ones will follow these settings.',
      moves: changed ? moves : [],
      acts: [
        btnOf(
          'Save settings',
          () => {
            if (!changed) return this.setState({ error: 'Nothing was changed.' });
            if (wrong) return this.setState({ error: 'Every amount must be a number.' });
            return this.send('settings', { auto: d.auto, limits: d.limits, diff: d.diff }, { sd: null, moves: null, note: 'Settings saved.' });
          },
          true,
        ),
        ...(changed ? [btnOf('Cancel', () => this.setState({ sd: null, error: '' }))] : []),
      ],
      fixed: [
        'A person decides whenever a check fails.',
        'Possible fraud can’t be approved until someone calls the vendor.',
        'Whoever corrects the AI reading can’t approve that invoice.',
        'Two people are needed to change a bank account.',
        'Money goes only to the bank account in our vendor record.',
      ].map((t) => ({ t })),
    };
  }
  // Shows what new settings would do before anyone saves them.
  foresee() {
    clearTimeout(this.sooner);
    const { auto, limits, diff } = this.state.sd;
    this.sooner = setTimeout(async () => {
      const got = await this.ask('/api/do/settings-preview', { auto, limits, diff });
      if (got.ok && this.state.sd) this.setState({ moves: got.body.moves });
    }, 250);
  }
  logPage() {
    const { view, log, lf, query } = this.state;
    if (view !== 'log') return {};
    const q = plain(query),
      names = PEOPLE.map((u) => u.name),
      kinds = [
        ['all', 'All', () => true],
        ['people', 'People', (l) => names.includes(l.who) && l.who !== 'Admin'],
        ['app', 'App', (l) => !names.includes(l.who)],
        ['admin', 'Admin', (l) => l.who === 'Admin'],
      ],
      rows = log.filter(kinds.find((k) => k[0] === lf)[2]).filter((l) => !q || plain(l.who + l.what + l.detail).includes(q));
    return {
      show: true,
      tabs: kinds.map(([k, label, f]) => ({
        label,
        count: log.filter(f).length,
        on: k === lf,
        weight: k === lf ? 600 : 500,
        bg: k === lf ? 'var(--pick)' : 'transparent',
        pick: () => this.setState({ lf: k }),
      })),
      none: !rows.length,
      rows: rows.map((l) => ({
        ...l,
        what: l.what.charAt(0).toUpperCase() + l.what.slice(1),
        ref: l.ref ? (l.ref.inv ? 'invoice' : l.ref.po ? 'PO' : 'vendor') : '',
        go: !l.ref ? null : l.ref.inv ? () => this.seeInv(l.ref.inv) : l.ref.po ? () => this.visit('orders', { open: l.ref.po }) : () => this.visit('vendors', { ven: l.ref.ven }),
      })),
    };
  }
  signPage() {
    const { view, su, sp } = this.state;
    if (view !== 'signin') return {};
    return {
      show: true,
      u: su,
      p: sp,
      setU: (e) => this.setState({ su: e.target.value, error: '' }),
      setP: (e) => this.setState({ sp: e.target.value, error: '' }),
      go: () => this.signIn(su, sp),
      hint: this.state.locked ? '' : 'On your own computer, the password can stay empty.',
      key: (e) => {
        if (e.key === 'Enter') this.signIn(su, sp);
      },
    };
  }
  play(from = 0) {
    clearTimeout(this.timer);
    // The checks stop at the last one that found something. Nothing after it was checked.
    const { o, i, loose } = this.home(this.state.inv),
      checks = (i && (loose ? unread(loose, i, o).checks : i.x && i.x.checks)) || [],
      found = checks.map((c) => c.state === 'hold' || c.state === 'bad').lastIndexOf(true),
      end = found < 0 ? 7 : found + 1;
    const step = (k) => {
      this.setState({ run: k < end ? k : null, act: '', error: '' });
      if (k < end) this.timer = setTimeout(() => step(k + 1), k === 1 ? 1500 : 850);
    };
    step(from);
  }
  decide(to, why) {
    const { i } = this.home(this.state.inv);
    this.send('decide', { no: i.no, to, why, seen: i.mark }, { act: '', actWhy: '' });
  }
  sameItem() {
    this.send('same-item', { no: this.state.inv });
  }
  async again() {
    const got = await this.send('retry', { no: this.state.inv });
    if (got) this.watch(got.job);
  }
  // Follows one file while the app works on it: these are the real steps, as the server reports them.
  watch(job) {
    clearTimeout(this.timer);
    this.setState({ view: 'invoice', job, inv: '', from: 'invoices', run: null, act: '', error: '', note: '', query: '', heard: '' });
    this.follow();
  }
  async follow() {
    clearTimeout(this.timer);
    const { job } = this.state;
    if (!job) return;
    await this.load();
    const j = this.state.jobs.find((x) => x.id === job);
    if (this.state.job !== job) return;
    if (!j) {
      this.visit('invoices');
      return;
    }
    if (!j.done) {
      this.timer = setTimeout(() => this.follow(), 500);
      return;
    }
    if (!j.nos.length) {
      this.visit('invoices');
      return;
    }
    const file = this.home(j.nos[0]).loose && this.home(j.nos[0]).i.fileOnly;
    this.setState({ job: null, inv: j.nos[0], heard: j.note });
    if (!file) this.play(2);
  }
  async upload(file) {
    if (!file || this.state.busy) return;
    const data = new FormData();
    data.append('file', file);
    data.append('sender', this.state.us);
    this.setState({ busy: true, error: '' });
    const got = await this.ask('/api/upload', data);
    this.setState({ busy: false });
    if (got.ok) this.watch(got.body.job);
    else this.setState({ error: got.body.detail });
  }
  async run(file) {
    const got = await this.send('sample', { file });
    if (got) this.watch(got.job);
  }
  // ---- The inbox
  openInbox() {
    this.visit('inbox', { copied: false });
  }
  mailRows(list) {
    return list.flatMap((m) => {
      const base = { subject: m.subject, from: m.from, when: m.when, file: m.junk ? `${m.file}, found in Spam` : m.file };
      if (m.jobs.length)
        return [{ ...base, reading: true, button: 'Watch live', aria: `Watch the checks on ${m.subject}`, go: m.jobs[0] === 'starting' ? null : () => this.watch(m.jobs[0]) }];
      if (!m.nos.length) return [{ ...base, done: true, label: 'Skipped', color: 'var(--idle)', icon: 'M7.5 12h9', t: m.skip }];
      return m.nos
        .filter((no) => this.home(no).i)
        .map((no) => {
          const p = this.invoicePage(no);
          return { ...base, done: true, label: p.label, color: p.color, icon: p.icon, t: p.t, button: 'Open invoice', aria: `Open ${no}`, go: () => this.seeInv(no) };
        });
    });
  }
  inboxPage() {
    const { view, mail, heard, copied, lf } = this.state;
    if (view !== 'inbox') return {};
    const kinds = [
        ['all', 'All', () => true],
        ['inv', 'With invoice', (m) => m.nos.length + m.jobs.length > 0],
        ['skip', 'Skipped', (m) => !(m.nos.length + m.jobs.length)],
      ],
      on = kinds.some((k) => k[0] === lf) ? lf : 'all',
      rows = mail.filter(kinds.find((k) => k[0] === on)[2]);
    const box = this.state.inbox,
      busy = this.state.busy,
      look2 = !box.on
        ? ['Not connected', 'var(--idle)', 'M7.5 12h9']
        : box.error
          ? ['Needs attention', 'var(--attention)', GROUPS.attention[2]]
          : ['Connected', 'var(--done)', GROUPS.done[2]];
    const trial = this.state.demo ? [btnOf('Send a sample email', () => this.send('mail-sample', {}, { heard: 'A sample email just arrived.' }), !box.on)] : [];
    return {
      show: true,
      on: box.on,
      hasMail: mail.length > 0,
      label: look2[0],
      color: look2[1],
      icon: look2[2],
      t: box.on ? box.address : 'No inbox is connected yet',
      n:
        heard ||
        (box.on
          ? box.error || 'Checked every 20 seconds. Email an invoice here and it shows up below, already checked.'
          : 'Send a sample email to see it work. To connect a real inbox, add a new Gmail address and its app password in the hosting settings, then restart the app.'),
      acts: [
        ...(box.on
          ? [
              btnOf(copied ? 'Copied' : 'Copy address', () => {
                this.copy(box.address);
                this.setState({ copied: true });
              }),
              btnOf(
                busy ? 'Checking…' : 'Check inbox',
                () => this.send('mail-check', {}, (got) => ({ heard: got.error || (got.found ? 'A new email just arrived.' : 'No new email.') })),
                true,
              ),
            ]
          : []),
        ...trial,
      ],
      none: !rows.length,
      rows: this.mailRows(rows),
      tabs: kinds.map(([k, label, f]) => ({
        label,
        count: mail.filter(f).length,
        on: k === on,
        weight: k === on ? 600 : 500,
        bg: k === on ? 'var(--pick)' : 'transparent',
        pick: () => this.setState({ lf: k }),
      })),
      rules: [
        ['Takes PDFs and photos', 'Every one attached is checked. One file can hold several invoices.'],
        ['Skips the rest', 'Logos, signatures and other files are left alone.'],
        ['Spots faked senders', 'An address that fails the mail provider’s own test is held as possible fraud.'],
        ['Never takes orders', 'Text in an email can’t change a rule or a bank account.'],
        ['Never counts one twice', 'An email that was already handled is never handled again.'],
      ].map(([k, v]) => ({ k, v })),
    };
  }
  place() {
    const { i } = this.home(this.state.inv);
    this.send('place', { no: i.no, seen: i.mark }, { act: '' });
  }
  // ---- Payments
  due() {
    return this.state.orders.flatMap((o) => o.invoices.filter((i) => i.tone === 'ok' && !i.paid).map((i) => ({ o, i })));
  }
  async download() {
    const got = await this.send('pay', {}, (x) => ({ note: `Payment list downloaded: ${x.sum}. Upload it to your bank to pay.` }));
    if (got) window.location.assign(`/api/payments/${got.id}.csv`);
  }
  sums(due) {
    return [...new Set(due.map((x) => x.o.cur))].map((c) => {
      const mine = due.filter((x) => x.o.cur === c);
      return { count: `${mine.length} ${mine.length === 1 ? 'invoice' : 'invoices'} in ${c}`, sum: money(sum(mine.map((x) => x.i.total)), c) };
    });
  }
  invoicesPage() {
    const { view, filter, query, who, orders, strays, loose, lists, note, us } = this.state,
      q = plain(query),
      can = ['asha', 'meera'].includes(who),
      to = (v) => () => this.visit(v);
    const due = this.due(),
      base = {
        all: to('invoices'),
        toPay: to('pay'),
        toAdd: to('add'),
        toInbox: () => this.openInbox(),
        list: view === 'invoices',
        add: view === 'add',
        pay: view === 'pay',
        payCount: due.length,
        note,
      },
      seeInv = (no) => () => this.seeInv(no);
    if (view === 'invoices') {
      const all = [...loose.map((x) => x.i), ...strays.map((x) => x.i), ...orders.flatMap((o) => o.invoices)].map((i) => {
        const p = this.invoicePage(i.no);
        return {
          no: i.no,
          vendor: p.vendor,
          label: p.label,
          color: p.color,
          icon: p.icon,
          t: p.t,
          n: p.n,
          po: p.lost ? '' : p.po,
          lost: p.lost,
          toOrder: p.toOrder,
          date: i.date,
          total: p.total,
          group: p.group,
          passed: p.stages.filter((k) => k.color === 'var(--done)').length,
          dots: p.stages.map((k) => ({ bg: k.color === 'var(--idle)' ? 'var(--track)' : k.color })),
          at: Date.parse(i.date),
          open: seeInv(i.no),
        };
      });
      const order = Object.keys(IGROUPS),
        mark = { ...Object.fromEntries(Object.entries(GROUPS).map(([k, x]) => [k, [x[1], x[2]]])), no: ['var(--idle)', CROSS] },
        rank = (r) => (r.label === 'Possible fraud' ? -1 : order.indexOf(r.group));
      const rows = all
        .filter((r) => (q || TABS[tabFor(filter)][3].includes(r.group)) && (!q || plain(r.no + r.vendor + r.po).includes(q)))
        .sort((a, b) => rank(a) - rank(b) || b.at - a.at);
      return {
        ...base,
        rows,
        none: rows.length ? '' : q ? 'No invoices match your search.' : tabFor(filter) === 'todo' ? 'You’re all caught up.' : 'No invoices here.',
        explain: q
          ? 'Searching every invoice.'
          : {
              todo: 'These need review, most urgent first.',
              waiting: 'Nothing to do yet. These wait for a delivery.',
              done: 'Approved or rejected. The reason is kept with each one.',
              all: 'Every invoice.',
            }[tabFor(filter)],
        filters: tabsOf(
          all,
          (r) => r.group,
          q ? 'all' : tabFor(filter),
          (k) => this.setState({ filter: k, query: '' }),
        ),
      };
    }
    if (view === 'add') {
      const box = this.state.inbox,
        S = this.state.samples;
      return {
        ...base,
        demo: this.state.demo,
        busy: this.state.busy,
        from: us,
        setFrom: (e) => this.setState({ us: e.target.value, error: '' }),
        upload: () => document.getElementById('file').click(),
        picked: (e) => {
          const file = e.target.files[0];
          e.target.value = '';
          this.upload(file);
        },
        dropClass: this.state.over ? 'drop over' : 'drop',
        over: (e) => {
          e.preventDefault();
          if (!this.state.over) this.setState({ over: true });
        },
        out: () => this.setState({ over: false }),
        drop: (e) => {
          e.preventDefault();
          this.setState({ over: false });
          this.upload(e.dataTransfer.files[0]);
        },
        mailText: box.on ? `Taken from ${box.address} automatically, with no clicks.` : 'No inbox is connected yet. Send a sample from the Inbox page.',
        mails: this.mailRows(this.state.mail.slice(0, 2)).slice(0, 2),
        sampleText: 'Each one tests something different. Running one again never adds a second copy.',
        samples: S.map((x) => ({ label: x.label, about: x.about, aria: `Run sample: ${x.label}`, go: () => this.run(x.file) })),
      };
    }
    if (view === 'pay')
      return {
        ...base,
        canPay: can && due.length > 0,
        payWho: can ? '' : 'Asha or Meera downloads it.',
        download: () => this.download(),
        due: due.length > 0,
        nothing: !due.length,
        totals: this.sums(due),
        lists: lists.map((l) => ({ ...l, href: can ? `/api/payments/${l.id}.csv` : '' })),
        noLists: !lists.length,
        dueRows: due.map(({ o, i }) => ({
          no: i.no,
          vendor: o.vendor,
          account: `Account ending ${vendorOf(o).bank.replace(/ /g, '').slice(-4)}`,
          by: i.status === A ? 'The app' : i.status.replace(/^Approved by /, '').replace(/^Approved$/, 'Asha Rao') + (i.forced ? ', as an exception' : ''),
          total: money(i.total, o.cur),
          open: seeInv(i.no),
        })),
      };
    return base;
  }
  draftOf(o, i) {
    const rec = vendorOf(o);
    const adds = Number(sum(i.paper.map((b) => b.q * b.price * (1 + rate(b.tx)))).toFixed(2));
    return {
      no: i.no,
      from: i.from || rec.email,
      date: i.date,
      po: i.noPo ? '' : i.paperPo || o.id,
      lines: i.paper.map((b) => ({ q: num(b.q), p: String(b.price) })),
      total: num(adds),
      payTo: i.payTo || rec.bank,
      ...(i.paperTotal && Math.abs(i.paperTotal - adds) > 0.01 ? { total: num(i.paperTotal), own: true } : {}), // a total typed by hand stays; one that adds up follows the lines
    };
  }
  openChange(o, i) {
    this.setState({ act: 'change', error: '', change: this.draftOf(o, i) });
  }
  async saveChange() {
    const { inv, change: c } = this.state;
    const got = await this.send('change', { no: inv, from: c.from, date: c.date, po: c.po, lines: c.lines, total: c.total, payTo: c.payTo }, { act: '', change: null });
    if (got) this.play();
  }
  openFix(i) {
    this.setState({
      act: 'fix',
      error: '',
      fix: { no: i.no, lines: i.bill.map((b) => ({ q: num(b.q), p: String(b.price) })), total: num(i.total), number: i.printed || '', date: i.date },
    });
  }
  saveFix() {
    const { inv, fix } = this.state,
      { i } = this.home(inv);
    this.send('fix', { ...fix, no: inv, seen: i.mark }, (got) => ({ act: '', fix: null, inv: got.no }));
  }
  home(no) {
    const { orders, strays, loose } = this.state,
      o = orders.find((x) => x.invoices.some((i) => i.no === no));
    if (o) return { o, i: o.invoices.find((x) => x.no === no) };
    const s = strays.find((x) => x.i.no === no);
    if (s) return { o: orders.find((x) => x.id === s.po), i: s.i, stray: true };
    const l = loose.find((x) => x.i.no === no);
    return l ? { o: standIn(l), i: l.i, loose: l.why } : {};
  }
  // ---- One invoice: the live run and its answer
  invoicePage(one) {
    if (!one && this.state.job) return this.jobPage();
    const { who, act, actWhy } = this.state,
      inv = one || this.state.inv,
      run = one ? null : this.state.run,
      { o, i, stray, loose } = this.home(inv);
    if (!o) return { r: Object.fromEntries(PLACES.map((k) => [k, {}])), w: {}, shots: [], stages: [] };
    const now = i.x || unread(loose, i, o),
      rec = vendorOf(o),
      can = ['asha', 'meera'].includes(who),
      live = run !== null,
      name = nick(o);
    const lit = live ? LIGHT[run] : now.marks[0],
      glow = live ? GLOW.live : GLOW[now.marks[1]],
      r = Object.fromEntries(PLACES.map((k) => [k, lit.includes(k) ? { bg: glow[0], line: glow[1], fg: '#1d2b2e' } : { bg: 'transparent', line: 'none', fg: 'var(--ink)' }]));
    const btn = (label, go, main) => ({
        label,
        go,
        bg: main ? 'var(--go)' : 'var(--surface)',
        fg: main ? 'var(--goText)' : 'var(--ink)',
        edge: main ? 'var(--go)' : 'var(--field)',
      }),
      openAct = (k, text) => () => this.setState({ act: k, actWhy: text || '', error: '' }),
      cancel = btn('Cancel', () => this.setState({ act: '', error: '' }));
    const total = money(i.total, o.cur),
      either = can ? '' : ' Asha or Meera decides.',
      A2 = GROUPS.attention,
      tidy = (t) => t.charAt(0).toUpperCase() + t.slice(1);
    let s;
    if (i.tone === 'ok')
      s = {
        label: 'Approved',
        color: 'var(--done)',
        icon: GROUPS.done[2],
        t: i.forced
          ? `${i.status}, as an exception`
          : i.status === A
            ? 'Everything matched, so the app approved it'
            : i.status === 'Approved'
              ? 'Everything matched, and it was approved'
              : `Everything matched, and ${i.status.slice(12)} approved it`,
        more: i.forced ? tidy(i.why.replace('Exception: ', 'Reason: ')) : '',
        n: i.paid ? `No action. It is on the payment list of ${i.paid}.` : 'No action. It goes on the next payment list.',
        acts: [],
      };
    else if (i.tone === 'no')
      s = { label: 'Rejected', color: 'var(--idle)', icon: CROSS, t: `${i.status}, so it won’t be paid`, more: `Reason: ${i.why}`, n: 'No action.', acts: [] };
    else if (loose) s = this.looseCard(loose, i, o, { btn, openAct, name, can });
    else if (now.fake)
      s = {
        label: 'Possible fraud',
        color: 'var(--fraud)',
        icon: A2[2],
        t: onlyMsg(now.trick) ? 'It tries to give the app instructions' : `This may not be from ${name}`,
        more: onlyMsg(now.trick)
          ? 'A message on the invoice tells the app what to do. The app never follows text on an invoice.'
          : now.trick.from && now.trick.pay
            ? 'It came from an address that isn’t in our record, and asks to be paid somewhere new.'
            : now.trick.from
              ? 'It came from an address that isn’t in our record.'
              : now.trick.pay
                ? 'It asks to be paid to an account that isn’t in our record.'
                : now.trick.spoof
                  ? 'The email provider couldn’t confirm who really sent it.'
                  : now.trick.tax
                    ? 'It shows a tax ID that isn’t the one in our record.'
                    : 'The company name on it isn’t the one in our record.',
        n: `Call ${name} on the number in our record. Don’t reply to the email.${either}`,
        acts: [btn(`Call ${name}`, openAct('call'), true)],
      };
    else if (now.stop)
      s = {
        label: 'Blocked vendor',
        color: A2[1],
        icon: CROSS,
        t: `${name} is blocked, so nothing is paid to them`,
        more: rec.blocked ? `Reason: ${rec.blocked}.` : '',
        n: `Reject it, or unblock the vendor first.${either}`,
        acts: [btn('Reject invoice', openAct('reject'), true), btn('Open vendor', () => this.visit('vendors', { ven: o.vendor }))],
      };
    else if (now.twin && now.twin.how === 'number')
      s = {
        label: 'Possible duplicate',
        color: A2[1],
        icon: A2[2],
        t: `Its number is already used by ${now.twin.no}`,
        more: 'The date or total is different, so one of them may be a corrected version.',
        n: `Compare the two, then reject the one that’s wrong.${either}`,
        acts: [btn(`Open ${now.twin.no}`, () => this.seeInv(now.twin.no), true), btn('Reject invoice', openAct('reject')), btn('It’s a different invoice', openAct('anyway'))],
      };
    else if (now.twin)
      s = {
        label: 'Possible duplicate',
        color: A2[1],
        icon: A2[2],
        t: `This looks like a duplicate of ${now.twin.no}`,
        more: `Paying both would pay ${total} twice.${now.twin.tone === 'ok' ? ` ${now.twin.no} is already approved.` : ''}`,
        n: `Compare the two and reject the duplicate.${either}`,
        acts: [btn('Reject duplicate', openAct('reject', `Duplicate of ${now.twin.no}`), true), btn('It’s a different invoice', openAct('anyway'))],
      };
    else if (now.off)
      s = {
        label: 'On hold',
        color: A2[1],
        icon: A2[2],
        t: now.off.t,
        more: now.says.off,
        n: i.slip
          ? `Check every figure against the file, and correct what was misread.${either}`
          : i.blurry
            ? `Check every figure against the picture, or ask ${name} for a clear copy.${either}`
            : now.off.same
              ? `Say whether it is the same item.${either}`
              : now.off.sums
                ? `Compare them with the invoice, and correct anything the AI misread.${either}`
                : `Ask ${name} for a corrected invoice.${either}`,
        acts: i.blurry
          ? [btn('Check AI reading', () => this.openFix(i), true), btn(`Email ${name}`, openAct('ask')), btn('Reject invoice', openAct('reject'))]
          : now.off.same
            ? [btn('It’s the same item', () => this.sameItem(), true), btn(`Email ${name}`, openAct('ask')), btn('Reject invoice', openAct('reject'))]
            : now.off.sums
              ? [btn('Correct AI reading', () => this.openFix(i), true), btn(`Email ${name}`, openAct('ask')), btn('Reject invoice', openAct('reject'))]
              : [btn(`Email ${name}`, openAct('ask'), true), ...(now.off.hard ? [] : [btn('Approve as exception', openAct('anyway'))]), btn('Reject invoice', openAct('reject'))],
      };
    else if (now.lost)
      s = {
        label: 'PO to confirm',
        color: A2[1],
        icon: A2[2],
        t: i.poSaid ? `We have no open order ${i.poSaid}` : 'It shows no PO number',
        more: `The vendor and the item fit ${o.id}.`,
        n: `Confirm the PO, or ask ${name}.${either}`,
        acts: [btn(`Confirm ${o.id}`, () => this.place(), true), btn(`Email ${name}`, openAct('ask')), btn('Reject invoice', openAct('reject'))],
      };
    else if (now.wrong)
      s = {
        label: 'On hold',
        color: A2[1],
        icon: A2[2],
        t: `It charges ${money(now.tooMuch, o.cur)} too much, before tax`,
        more: tidy(now.says.wrong.split(' That is ')[0]),
        n: i.asked ? `Wait for ${name}’s corrected invoice. When it arrives, reject this one.` : `Ask ${name} for a corrected invoice.${either}`,
        acts: [btn(i.asked ? 'Open email' : `Email ${name}`, openAct('ask'), !i.asked), btn('Approve as exception', openAct('anyway')), btn('Reject invoice', openAct('reject'))],
      };
    else if (now.slow)
      s = {
        label: now.slow.kind === 'service' ? 'Waiting for the work' : 'Waiting for delivery',
        color: 'var(--idle)',
        icon: GROUPS.waiting[2],
        t: tidy(now.says.slow.replace(/^.*?: /, '').replace(/\.$/, '')),
        more: 'Everything else matches.',
        n: `No action. ${i.needs ? 'Asha or Meera approves it' : 'The app approves it'} once the rest ${now.slow.kind === 'service' ? 'is done' : 'arrives'}.`,
        see: true,
        acts: [btn('Approve as exception', openAct('anyway')), btn('Reject invoice', openAct('reject'))],
      };
    else
      s = {
        label: 'Ready to approve',
        color: 'var(--approve)',
        icon: GROUPS.approve[2],
        t: can && i.fixedBy !== who ? 'Everything matches. It needs your approval' : 'Everything matches. It needs approval',
        more: i.why,
        n: i.fixedBy
          ? i.fixedBy === who || !can
            ? `${i.fixedBy === 'asha' ? 'Meera' : i.fixedBy === 'meera' ? 'Asha' : 'Asha or Meera'} approves it.`
            : 'Compare the correction with the invoice, then approve it if you agree.'
          : can
            ? 'Approve it if you agree.'
            : 'Asha or Meera approves it.',
        acts: [btn(`Approve ${total}`, () => this.decide('approve'), true), btn('Reject invoice', openAct('reject'))],
      };
    if (i.fixedBy === who) s.acts = s.acts.filter((a) => !a.label.startsWith('Approve') && !a.label.startsWith('It’s'));
    if (stray) s.acts = s.acts.filter((a) => !a.label.startsWith('Approve') && (!a.label.startsWith('It’s') || now.off));
    if (!openTone(i) && can && !i.paid && !i.fileOnly && (stray || loose || o.g !== 'done')) s.acts = [btn('Undo decision', openAct('undo'))];
    const boss = who === 'admin',
      locked =
        !boss || loose
          ? ''
          : i.paid
            ? 'It is on a downloaded payment list, so it can’t be changed.'
            : !stray && o.g === 'done'
              ? 'Its order is complete, so it can’t be changed.'
              : '';
    const acts = [
        ...(boss && !locked && !loose ? [btn('Edit invoice', () => this.openChange(o, i), true)] : []),
        ...(can || s.free ? s.acts : []),
        ...(s.see ? [btn('Open pending goods', () => this.visit('received'))] : []),
      ],
      at = act === 'change' ? (boss && !locked ? act : '') : act && can && s.acts.length ? act : '';
    const forms = {
      call: {
        formTitle: `Call ${o.vendor}`,
        phone: rec.phone,
        formText:
          'This number is from our own vendor record. Ask whether they sent this invoice and whether their bank details changed. Never use a number printed on the invoice.',
        formActs: [
          btn('Reject as fraud', () => this.decide('reject', `${name} said by phone that they didn’t send it`), true),
          btn('Confirm as genuine', () => this.decide('confirm')),
          cancel,
        ],
      },
      reject: {
        formTitle: `Reject ${i.no}`,
        formText: 'It won’t be paid. The invoice and your reason stay in the activity log.',
        askWhy: true,
        formActs: [btn('Reject invoice', () => this.decide('reject', this.state.actWhy), true), cancel],
      },
      anyway: {
        formTitle: now.twin ? 'Approve it as a different invoice' : `Approve ${total} anyway`,
        formText: 'It will be approved under your name as an exception. Your reason stays in the activity log.',
        askWhy: true,
        formActs: [btn(`Approve ${total}`, () => this.decide('approve', this.state.actWhy), true), cancel],
      },
      undo: {
        formTitle: 'Undo this decision',
        formText: 'The checks run again, and a person decides. The first decision and your reason stay in the activity log.',
        askWhy: true,
        formActs: [btn('Undo decision', () => this.undo(this.state.actWhy), true), cancel],
      },
      ask: {
        formTitle: `Email ${name}`,
        formText: 'The app writes it from what the checks found. You send it from your own email.',
        mailTo: rec.email || i.from || 'the sender',
        mailSubject: foggy(i) && !i.slip ? `Clear copy needed: ${i.printed === '' ? 'your invoice' : `invoice ${i.no}`}` : `Correction needed: ${i.printed === '' ? 'your invoice' : `invoice ${i.no}`}`,
        mail:
          foggy(i) && !i.slip
            ? `${nobody(o) ? 'Hello' : `Dear ${o.vendor} team`},\n\nThank you for ${i.printed === '' ? 'your invoice' : `invoice ${i.no}`}. The copy we received isn’t clear enough to read safely.\n\nPlease send it again as the original PDF, or as a sharp scan.\n\nRegards,\n${PEOPLE.find((u) => u.id === who).name}\n${this.state.company.name}`
            : `${nobody(o) ? 'Hello' : `Dear ${o.vendor} team`},\n\nThank you for ${i.printed === '' ? 'your invoice' : `invoice ${i.no}`}. One thing needs correcting before we can pay it:\n\n${now.says && (now.says.off || (now.lost || loose ? 'It doesn’t show one of our purchase order numbers. Please add the number we gave you.' : now.says.wrong))}\n\nPlease send a corrected invoice.\n\nRegards,\n${PEOPLE.find((u) => u.id === who).name}\n${this.state.company.name}`,
        formActs: [
          btn(
            this.state.copied ? 'Copied' : 'Copy email',
            () => {
              this.copy(this.mailText);
              this.setState({ copied: true });
            },
            true,
          ),
          ...(i.asked ? [] : [btn('Mark as sent', () => this.send('asked', { no: i.no }, { act: '' }))]),
          cancel,
        ],
      },
    };
    const fx =
        this.state.fix && this.state.fix.no === inv
          ? this.state.fix
          : { no: inv, lines: i.bill.map((b) => ({ q: num(b.q), p: String(b.price) })), total: num(i.total), number: i.printed || '', date: i.date },
      gaps = i.blurry ? ['number', 'date'] : i.gaps || [],
      setText = (key) => (e) => this.setState({ error: '', fix: { ...fx, [key]: e.target.value } }),
      setFix = (k, key) => (e) =>
        this.setState({ error: '', fix: k < 0 ? { ...fx, total: e.target.value } : { ...fx, lines: fx.lines.map((x, n) => (n === k ? { ...x, [key]: e.target.value } : x)) } });
    forms.fix = {
      formTitle: i.blurry ? 'Check the AI reading' : 'Correct AI reading',
      formText: i.blurry
        ? 'Compare every figure with the picture, and correct anything the AI misread. Save it even if nothing is wrong. Someone else then approves it.'
        : 'Change only what was misread, so it says what the invoice says. All the checks run again, and someone else has to approve it.',
      fields: true,
      fixes: [
        ...(gaps.includes('number') ? [{ label: 'Invoice number', value: fx.number, set: setText('number') }] : []),
        ...(gaps.includes('date') ? [{ label: 'Invoice date', value: fx.date, set: setText('date') }] : []),
        ...i.bill.flatMap((b, k) => [
          { label: `${b.item}, quantity`, value: fx.lines[k].q, set: setFix(k, 'q') },
          { label: `${b.item}, unit price`, value: fx.lines[k].p, set: setFix(k, 'p') },
        ]),
        { label: 'Total with tax', value: fx.total, set: setFix(-1) },
      ],
      formActs: [btn('Save and recheck', () => this.saveFix(), true), cancel],
    };
    const ch = this.state.change && this.state.change.no === inv ? this.state.change : this.draftOf(o, i),
      put = (patch) => this.setState({ error: '', change: { ...ch, ...patch } }),
      at2 = (key) => (e) => put({ [key]: e.target.value });
    const line = (k, key) => (e) => {
      const lines = ch.lines.map((x, n) => (n === k ? { ...x, [key]: e.target.value } : x)),
        sumUp = sum(lines.map((x, n) => (val(x.q) * val(x.p) || 0) * (1 + rate(i.bill[n].tx))));
      put({ lines, ...(ch.own ? {} : { total: num(Number(sumUp.toFixed(2))) }) });
    };
    forms.change = {
      formTitle: 'Edit invoice, for testing',
      formText: 'This changes the invoice itself. The app then runs all 7 checks again and decides as usual, as if it had arrived this way.',
      fields: true,
      fixes: [
        { label: 'Sent from', value: ch.from, set: at2('from') },
        { label: 'Invoice date', value: ch.date, set: at2('date') },
        { label: 'PO number (empty for none)', value: ch.po, set: at2('po') },
        ...i.bill.flatMap((b, k) => [
          { label: `${b.item}, quantity`, value: ch.lines[k].q, set: line(k, 'q') },
          { label: `${b.item}, unit price`, value: ch.lines[k].p, set: line(k, 'p') },
        ]),
        { label: 'Total with tax', value: ch.total, set: (e) => put({ total: e.target.value, own: true }) },
        { label: 'Pay to', value: ch.payTo, set: at2('payTo') },
      ],
      formActs: [btn('Save and recheck', () => this.saveChange(), true), cancel],
    };
    const form = at ? forms[at] : {};
    this.mailText = form.mail;
    const MARK = { ok: ['var(--done)', GROUPS.done[2]], hold: ['var(--attention)', A2[2]], bad: ['var(--fraud)', A2[2]], skip: ['var(--idle)', 'M7.5 12h9'] },
      passed = now.checks.filter((c) => c.state === 'ok').length;
    const stages = now.checks.map((c, k) => {
      const st = !live || k < run ? c.state : k === run ? 'active' : 'todo',
        m = MARK[st];
      return {
        name: c.name,
        mark: !!m,
        active: st === 'active',
        todo: st === 'todo',
        color: m && m[0],
        icon: m && m[1],
        fg: st === 'todo' || st === 'skip' ? 'var(--soft)' : 'var(--ink)',
        say: m ? c.say : st === 'active' ? `${STAGES[k][1]}${STAGES[k][1].endsWith('?') ? '' : '…'}` : '',
        sayColor: st === 'hold' ? 'var(--attention)' : st === 'bad' ? 'var(--fraud)' : 'var(--soft)',
      };
    });
    return {
      ...s,
      ...form,
      form: !!at,
      locked,
      canFix: !live && !(now.off && now.off.sums) && can && !loose && !stray && !now.lost && !at && !now.fake && !now.twin && (i.tone === 'hold' || i.tone === 'ready'),
      fixIt: () => this.openFix(i),
      why: actWhy,
      setWhy: (e) => this.setState({ error: '', actWhy: e.target.value }),
      acts,
      buttons: !at && acts.length > 0,
      r,
      no: i.no,
      vendor: o.vendor,
      date: i.date,
      total: i.total ? total : '',
      po: o.id,
      group: groupOf(s.label),
      lost: !!i.noPo || !!loose,
      hasPo: !i.noPo && !loose,
      toOrder: () => this.visit('orders', { open: o.id }),
      backTo: stray || loose || this.state.from ? 'All invoices' : o.id,
      sender: i.from || 'Sender not given',
      city: rec.city,
      taxId: rec.tax,
      running: live,
      settled: !live,
      at: live ? run + 1 : 0,
      asking: live ? STAGES[run][1] : '',
      shots: shotsOf(i, live ? LIGHT[run] : now.marks[0], glow),
      shotNote: i.sha
        ? Object.keys(i.boxes || {}).length || loose
          ? 'Select the page to open it full size.'
          : 'This is a scan, so its parts can’t be lit up. Select it to open it full size.'
        : '',
      viaText: i.via === 'upload' ? `Uploaded by ${i.who}${i.from ? '. Sent from' : ''}` : 'Received by email from',
      heading: loose && i.fileOnly ? i.no : `Invoice ${i.no}`,
      under: loose && i.fileOnly ? i.date : [o.vendor, i.date].filter(Boolean).join(', '),
      atText: `Check ${live ? run + 1 : 0} of 7`,
      told: live ? '' : this.state.heard,
      kin:
        i.family && !live
          ? i.family
              .filter((no) => this.home(no).i)
              .map((no) => ({ no, here: no === i.no ? 'page' : undefined, weight: no === i.no ? 600 : 500, line: no === i.no ? 'none' : 'underline', go: () => this.seeInv(no) }))
          : null,
      kinCount: i.family && i.family.length,
      match: !live && !now.pairs.length && now.lines.length > 0,
      lines: now.lines,
      pair: !live && now.pairs.length > 0,
      pairs: now.pairs,
      pairTitle: now.fake ? 'Comparison with vendor record' : 'Comparison with earlier invoice',
      pairA: 'This invoice',
      pairB: now.fake ? `Our record of ${name}` : now.twin ? now.twin.no : '',
      checksTitle: live ? 'Checks' : passed === 7 ? 'All 7 checks passed' : `${passed} of 7 checks passed`,
      stages,
      replay: () => this.play(),
      back: () => {
        clearTimeout(this.timer);
        this.setState(
          stray || loose || this.state.from
            ? { view: 'invoices', inv: '', heard: '', run: null, act: '', error: '' }
            : { view: 'orders', open: o.id, inv: '', run: null, act: '', error: '' },
        );
      },
    };
  }
  // While the app still reads the file, only the first steps have happened.
  jobPage() {
    const j = this.state.jobs.find((x) => x.id === this.state.job) || { file: '', stage: 0, say: '', pages: 1 },
      glow = GLOW.live,
      at = Math.min(j.stage, 1);
    const r = Object.fromEntries(PLACES.map((k) => [k, k === 'sender' ? { bg: glow[0], line: glow[1], fg: '#1d2b2e' } : {}]));
    return {
      r,
      heading: j.file,
      under: 'Being read now',
      hasPo: false,
      total: '',
      running: true,
      settled: false,
      atText: `Check ${at + 1} of 7`,
      asking: at ? 'What does it say?' : 'Opening the file',
      viaText: j.via === 'upload' ? `Uploaded by ${j.who}${j.from ? '. Sent from' : ''}` : 'Received by email from',
      sender: j.from || 'Sender not given',
      shots: j.sha && at ? shotsOf({ sha: j.sha, page: 1, pages: Math.min(j.pages, 4) }, [], glow) : [],
      shotNote: '',
      checksTitle: 'Checks',
      stages: STAGES.map(([name], k) => ({
        name,
        mark: k < at,
        active: k === at,
        todo: k > at,
        color: 'var(--done)',
        icon: GROUPS.done[2],
        fg: k > at ? 'var(--soft)' : 'var(--ink)',
        say: k < at ? `${j.pages === 1 ? 'One page' : `${j.pages} pages`}, opened.` : k === at ? j.say : '',
        sayColor: 'var(--soft)',
      })),
      backTo: 'All invoices',
      back: () => this.visit('invoices'),
    };
  }
  // Files and invoices that don't belong to one of our orders yet.
  looseCard(why, i, o, { btn, openAct, name, can }) {
    const A2 = GROUPS.attention,
      { who } = this.state,
      either = can ? '' : ' Asha or Meera decides.',
      reject = btn('Reject invoice', openAct('reject')),
      base = { color: A2[1], icon: A2[2] };
    const early = (i.early || []).map((t) => t.say).join(' ');
    const theirs = (i.early || []).find((t) => t.at === 2 && why !== 'credit'),
      apart = !i.unclear && (i.early || []).find((t) => t.at === 1); // a clear picture that was read in two different ways
    if (i.blurry && !i.slip && !(apart && theirs))
      return {
        ...base,
        label: 'On hold',
        t: apart ? apart.t : 'The picture isn’t clear enough',
        more: early,
        n: `Ask for a clear copy, or reject it.${either}`,
        acts: [btn(`Email ${name}`, openAct('ask'), true), reject],
      };
    if (i.slip && !theirs)
      return {
        ...base,
        label: 'On hold',
        t: 'The AI misread part of it',
        more: early,
        n: `Compare it with the file. Ask for a new copy, or reject it.${either}`,
        acts: [btn(`Email ${name}`, openAct('ask'), true), reject],
      };
    if (theirs)
      return {
        ...base,
        label: 'On hold',
        t: theirs.t,
        more: `${early}${why === 'vendor' && !nobody(o) ? ` ${o.vendor} isn’t in our vendor list either.` : ''}`,
        n: `Reject it if it isn’t ours to pay, or ask ${name} for a corrected invoice.${either}`,
        acts: [reject, btn(`Email ${name}`, openAct('ask'))],
      };
    if (why === 'vendor') {
      const adds = ['arjun', 'admin'].includes(who);
      return {
        ...base,
        label: 'Vendor to add',
        t: nobody(o) ? 'It doesn’t say who sent it' : `${o.vendor} isn’t in our vendor list`,
        more: early || 'There is no record to check this invoice against.',
        n: adds
          ? 'If they’re genuine, add them. Take the bank account from your contract, not from this invoice.'
          : 'Arjun adds them if they’re genuine, and it is checked again by itself. If not, reject it.',
        free: adds,
        acts: adds ? [btn('Add this vendor', () => this.visit('vendors', { vAct: 'add', vf: { name: o.vendor, cur: o.cur } }), true)] : [reject],
      };
    }
    if (why === 'order')
      return {
        ...base,
        label: 'PO to confirm',
        t: i.poSaid ? `We have no open order ${i.poSaid}` : 'It shows no PO number',
        more: early || `Nothing we ordered from ${name} fits it.`,
        n: `Ask ${name} which order it is for, or reject it.${either}`,
        acts: [btn(`Email ${name}`, openAct('ask'), true), reject],
      };
    if (why === 'credit')
      return {
        ...base,
        label: 'Credit note',
        t: 'This is a credit note, not a bill',
        more: 'The app doesn’t handle credit notes yet.',
        n: `Handle it by hand, then reject it here so it leaves the list.${either}`,
        acts: [reject],
      };
    if (why === 'file')
      return {
        ...base,
        label: 'File to replace',
        t: 'This file can’t be read',
        more: i.why,
        n: `Ask the sender for a new copy, and reject this one.${either}`,
        acts: [reject],
      };
    return {
      ...base,
      label: 'Not read yet',
      t: why === 'unread' ? 'The AI hasn’t read this one yet' : 'Something went wrong while checking it',
      more: i.why,
      n: 'Try again now.',
      free: true,
      acts: [btn('Try again', () => this.again(), true), ...(can ? [reject] : [])],
    };
  }
  // ---- Deliveries and orders
  receive() {
    const { rec } = this.state;
    this.send('receive', { po: rec.po, n: rec.n, q: rec.q, why: rec.why, from: rec.from }, (got) => ({ rec: null, told: got }));
  }
  save() {
    const { draft, open } = this.state;
    this.send('order-edit', { id: open, lines: draft.map((x) => ({ k: x.k, item: x.item, unit: x.unit, tx: x.tx, q: x.q, p: x.p })) }, { draft: null });
  }
  renderVals() {
    const { open, filter, query, draft, who, menu, form, view, tab, receipts, rec, told, orders: ORDERS } = this.state,
      admin = who === 'admin',
      q = query.trim().toLowerCase();
    const filters = tabsOf(
      ORDERS,
      (x) => x.g,
      q ? 'all' : tabFor(filter),
      (k) => this.setState({ filter: k, query: '' }),
    );
    const explain = q
      ? 'Searching every order.'
      : {
          todo: 'These need review, most urgent first.',
          waiting: 'Nothing to do yet. These wait for a delivery or an invoice.',
          done: 'Everything has arrived and is billed.',
          all: 'Every order.',
        }[tabFor(filter)];
    const rows = [...ORDERS]
      .sort((a, b) => (a.bad ? 0 : RANK[a.g]) - (b.bad ? 0 : RANK[b.g]))
      .filter((o) => q || TABS[tabFor(filter)][3].includes(o.g))
      .filter((o) => !q || plain(o.id + o.vendor + o.lines.map((l) => l.item).join()).includes(plain(q)))
      .map((o) => {
        const g = goods(o),
          got = sum(g.map((l) => l.received * l.price)),
          all = sum(g.map((l) => l.ordered * l.price));
        return {
          id: o.id,
          vendor: o.vendor,
          count: g.length > 1 ? `${g.length} items` : '',
          items: g.map((l) => l.item).join(', '),
          value: money(net(o), o.cur),
          recText:
            g.length > 1
              ? got >= all
                ? 'All items'
                : 'Some items'
              : g[0].received === g[0].ordered
                ? `All ${num(g[0].ordered)}`
                : `${num(g[0].received)} of ${num(g[0].ordered)}`,
          recW: pct(got / all),
          billText: billed(o) ? (billed(o) >= net(o) ? 'All of it' : money(billed(o), o.cur)) : 'Nothing',
          billW: pct(billed(o) / net(o)),
          t: o.t,
          n: o.n,
          ...look(o),
          open: () => this.setState({ open: o.id, draft: null, error: '', fresh: '' }),
        };
      });
    const p = view === 'orders' && ORDERS.find((o) => o.id === open),
      o = { lines: [], invoices: [], changes: [] };
    if (p)
      Object.assign(o, p, look(p), {
        fresh: this.state.fresh === p.id,
        value: money(net(p), p.cur),
        left: money(net(p) - billed(p), p.cur),
        due: due(p),
        over: p.lines.some((l) => sum(l.inv.map((i) => i[0])) > l.ordered),
        has: p.invoices.length > 0,
        empty: !p.invoices.length,
        invoices: p.invoices.map((i) => ({ ...i, open: () => this.visit('invoice', { inv: i.no }), total: money(i.total, p.cur), bg: TONE[i.tone][0], fg: TONE[i.tone][1] })),
        lines: p.lines.map((l) => {
          const asked = sum(l.inv.map((i) => i[0])),
            scale = Math.max(l.ordered, asked, l.charge ? 0 : l.received),
            wide = l.received / scale > 0.22;
          const text = l.charge ? 'No delivery needed' : `${num(l.received)} received`;
          return {
            item: l.item,
            ...lineState(l, p),
            orderedText: `${num(l.ordered)} ordered`,
            edge: pct(l.ordered / scale),
            recW: pct(l.received / scale),
            recIn: wide ? text : '',
            recOut: wide ? '' : text,
            noBill: !l.inv.length,
            segs: l.inv.flatMap(([n, s], k) => {
              const before = sum(l.inv.slice(0, k).map((i) => i[0])),
                over = Math.min(n, Math.max(0, before + n - l.ordered)),
                fits = n - over;
              const main = {
                w: pct(fits / scale),
                text: s === 1 ? `${num(n)} billed` : `${num(n)} ${s ? 'suspicious' : 'on hold'}`,
                bg: s === 1 ? 'var(--bill)' : s ? 'var(--odd)' : 'var(--wait)',
                fg: s === 1 ? 'var(--billText)' : s ? 'var(--oddText)' : 'var(--waitText)',
              };
              return over && !fits
                ? [{ w: pct(over / scale), text: `+${num(over)}`, bg: 'var(--over)', fg: 'var(--overText)' }]
                : over
                  ? [main, { w: pct(over / scale), text: `+${num(over)}`, bg: 'var(--over)', fg: 'var(--overText)' }]
                  : [main];
            }),
          };
        }),
      });
    const src = !p ? [] : draft || p.lines.map((l, k) => ({ k, item: l.item, unit: l.unit, tx: l.tx, q: String(l.ordered), p: String(l.price) }));
    const sheet = src.map((d) => {
      const l = p.lines[d.k],
        used = false,
        least = l ? Math.max(l.received, taken(l)) : 0,
        q = val(d.q),
        price = val(d.p),
        low = !!draft && q < least;
      return {
        ...d,
        nameEdit: !!draft && !l,
        nameText: !draft || !!l,
        qtyEdit: !!draft,
        qtyText: !draft,
        priceEdit: !!draft && !used,
        priceText: !draft || used,
        locked: !!draft && used,
        qtyShown: `${num(q)} ${d.unit}`,
        priceShown: money(price || 0, p.cur),
        hint: low ? `Below the ${num(least)} already received or billed. Its invoices are checked again.` : '',
        hintColor: 'var(--attention)',
        qLabel: `${d.item || 'New item'}, quantity ordered`,
        pLabel: `${d.item || 'New item'}, unit price`,
        amount: q > 0 && price > 0 ? money(q * price, p.cur) : '–',
        setItem: (e) => this.set(d.k, 'item', e.target.value),
        setQ: (e) => this.set(d.k, 'q', e.target.value),
        setP: (e) => this.set(d.k, 'p', e.target.value),
        drop: () => this.setState({ error: '', draft: draft.filter((x) => x.k !== d.k) }),
      };
    });
    const before = sum(src.map((d) => val(d.q) * val(d.p) || 0)),
      extra = sum(src.map((d) => val(d.q) * val(d.p) * rate(d.tx) || 0));
    const totals = p ? { net: money(before, p.cur), tax: money(extra, p.cur), all: money(before + extra, p.cur), left: money(Math.max(0, before - billed(p)), p.cur) } : {};
    const f = { lines: [] };
    if (form) {
      const each = form.lines.map((l) => val(l.q) * val(l.p) || 0),
        bare = sum(each),
        levy = sum(form.lines.map((l, n) => each[n] * rate(taxOf(l)))),
        put = (key) => (e) => this.put({ [key]: e.target.value });
      Object.assign(f, form, {
        listed: true,
        newer: false,
        vendors: this.state.vendors.filter((v) => !v.blocked).sort((a, b) => a.name.localeCompare(b.name)),
        id: nextId(ORDERS),
        part: form.terms === 'part',
        net: money(bare, form.cur),
        tax: money(levy, form.cur),
        all: money(bare + levy, form.cur),
        setCur: (e) => {
          const cur = e.target.value;
          this.put({ cur, lines: form.lines.map((l) => ({ ...l, tx: TAXES[cur][0], tn: '', tr: '' })) });
        },
        setTerms: put('terms'),
        setPct: put('pct'),
        setVendor: (e) => {
          const rec1 = this.state.vendors.find((x) => x.name === e.target.value),
            v = rec1 && usualOf(rec1);
          this.put({ vendor: e.target.value, ...(v ? { cur: v[0], lines: form.lines.map((l) => ({ ...l, tx: v[1], tn: '', tr: '' })) } : {}) });
        },
        add: () =>
          this.put({ lines: [...form.lines, blank(Math.max(...form.lines.map((l) => l.k)) + 1, ...['tx', 'tn', 'tr'].map((key) => form.lines[form.lines.length - 1][key]))] }),
        lines: form.lines.map((l, n) => {
          const at = (key) => (e) => this.line(l.k, { [key]: e.target.value });
          return {
            ...l,
            ...Object.fromEntries(Object.keys(TAXES).map((c) => [`in${c}`, c === form.cur])),
            other: l.tx === 'other',
            setTn: at('tn'),
            setTr: at('tr'),
            amount: each[n] ? money(each[n], form.cur) : '–',
            canDrop: form.lines.length > 1,
            setItem: at('item'),
            setKind: at('kind'),
            setQ: at('q'),
            setUnit: at('unit'),
            setP: at('p'),
            setTx: (e) => this.line(l.k, { tx: e.target.value, tn: e.target.value === 'other' && form.cur === 'USD' ? 'Sales tax' : l.tn }),
            drop: () => this.put({ lines: form.lines.filter((x) => x.k !== l.k) }),
          };
        }),
      });
    }
    const openOrder = (id) => () => this.visit('orders', { open: id }),
      record = (id, n, more) => () => {
        const l = ORDERS.find((x) => x.id === id).lines[n];
        this.visit('received', { tab: this.state.view === 'received' ? this.state.tab : 'due', rec: { po: id, n, q: String(l.ordered - l.received), why: '', ...more } });
      };
    const nav = {};
    for (const k of ['orders', 'received', 'home', 'vendors'])
      Object.assign(nav, {
        [k]: () => this.visit(k),
        [`${k}Now`]: view === k ? 'page' : undefined,
        [`${k}Color`]: view === k ? 'var(--ink)' : 'var(--soft)',
        [`${k}Weight`]: view === k ? 600 : 500,
        [`${k}Line`]: view === k ? 'inset 0 -3px 0 var(--go)' : 'none',
      });
    const here = ['invoice', 'invoices', 'add', 'pay', 'inbox'].includes(view);
    Object.assign(nav, {
      invoicesNow: here ? 'page' : undefined,
      invoicesColor: here ? 'var(--ink)' : 'var(--soft)',
      invoicesWeight: here ? 600 : 500,
      invoicesLine: here ? 'inset 0 -3px 0 var(--go)' : 'none',
    });
    if (p) {
      const n = p.lines.findIndex((l) => !l.charge && l.received < l.ordered && mayRecord(who, l));
      Object.assign(o, { canRecord: n >= 0, record: n >= 0 ? record(p.id, n) : null, recordLabel: n >= 0 && p.lines[n].kind === 'service' ? 'Record service' : 'Record goods' });
    }
    const hit = (...t) => !q || plain(t.join()).includes(plain(q)),
      HOLDS = { color: 'var(--attention)', icon: GROUPS.attention[2] },
      COMING = { color: 'var(--idle)', icon: GROUPS.waiting[2] },
      CAME = { color: 'var(--done)', icon: GROUPS.done[2] };
    const dueAll = ORDERS.flatMap((x) => x.lines.map((l, n) => ({ x, l, n })).filter(({ l }) => !l.charge && l.received < l.ordered))
      .map(({ x, l, n }) => ({ x, l, n, inv: heldFor(x, l) }))
      .sort((a, b) => !!b.inv - !!a.inv);
    const expected = dueAll
      .filter(({ x, l }) => hit(x.id, x.vendor, l.item))
      .map(({ x, l, n, inv }) => ({
        item: l.item,
        vendor: x.vendor,
        po: x.id,
        openOrder: openOrder(x.id),
        ...(inv ? HOLDS : COMING),
        label: inv ? 'Invoice waiting' : 'Pending',
        t: missing(l),
        n: inv
          ? `The ${money(inv.total, x.cur)} invoice ${inv.no} is waiting for this.`
          : late(x)
            ? 'No invoice is waiting for this.'
            : `This order is paid ${x.terms === 'In advance' ? 'in advance' : x.terms}, so nothing is held up.`,
        got: `${num(l.received)} of ${num(l.ordered)}`,
        w: pct(l.received / l.ordered),
        can: mayRecord(who, l),
        who: mayRecord(who, l) ? '' : l.kind === 'service' ? 'Arjun records this' : 'Kiran records this',
        button: l.kind === 'service' ? 'Record service' : 'Record goods',
        record: record(x.id, n),
        edge: inv ? 'var(--go)' : 'var(--field)',
        fill: inv ? 'var(--go)' : 'var(--surface)',
        text: inv ? 'var(--goText)' : 'var(--ink)',
      }));
    const history = receipts
      .map((r) => ({ r, x: ORDERS.find((y) => y.id === r.po) }))
      .filter(({ r, x }) => hit(x.id, x.vendor, x.lines[r.n].item))
      .map(({ r, x }) => {
        const l = x.lines[r.n],
          left = r.q - (r.back || 0),
          stuck = !admin && late(x) && l.received - taken(l) <= 0;
        return {
          date: r.date,
          item: l.item,
          vendor: x.vendor,
          po: x.id,
          openOrder: openOrder(x.id),
          qty: r.q < 0 ? `−${units(-r.q, l.unit)}` : units(r.q, l.unit),
          qColor: r.q < 0 ? 'var(--fraud)' : 'var(--ink)',
          by: r.by,
          why: r.q < 0 ? `Removed: ${r.why}` : r.back ? `${units(r.back, l.unit)} later removed` : '',
          can: r.q > 0 && left > 0 && x.g !== 'done' && !stuck && mayRecord(who, l),
          fixed:
            r.q < 0 || left <= 0
              ? ''
              : x.g === 'done'
                ? 'Order complete'
                : stuck
                  ? 'Fixed, already billed'
                  : mayRecord(who, l)
                    ? ''
                    : l.kind === 'service'
                      ? 'Only Arjun can'
                      : 'Only Kiran can',
          undo: record(x.id, r.n, { from: r.id, q: String(Math.min(left, l.received - (!admin && late(x) ? taken(l) : 0))) }),
        };
      });
    const g = {
      expected,
      history,
      due: tab === 'due' && expected.length > 0,
      past: tab === 'past' && history.length > 0,
      none: (tab === 'due' ? expected : history).length
        ? ''
        : q
          ? 'Nothing matches. Clear the search.'
          : tab === 'due'
            ? 'Everything we ordered has arrived.'
            : 'Nothing has been recorded yet.',
      explain:
        tab === 'due'
          ? 'Ordered goods and services that are still outstanding. Items holding up an invoice are listed first.'
          : 'All recorded receipts, newest first. Entries can be removed but never deleted, and complete orders can’t be changed.',
      told: told && told.head,
      then: told && told.then,
      seeOrder: told && openOrder(told.po),
      tabs: [
        ['due', 'Pending', dueAll.length, COMING],
        ['past', 'Received', receipts.length, CAME],
      ].map(([k, label, count, mark]) => ({
        label,
        count,
        ...mark,
        on: k === tab,
        weight: k === tab ? 600 : 500,
        bg: k === tab ? 'var(--pick)' : 'transparent',
        pick: () => this.setState({ tab: k, rec: null, told: null, error: '' }),
      })),
    };
    if (rec) {
      const x = ORDERS.find((y) => y.id === rec.po),
        l = x.lines[rec.n],
        back = rec.from !== undefined,
        inv = heldFor(x, l),
        n = val(rec.q),
        left = l.ordered - l.received,
        put = (key) => (e) => this.setState({ error: '', rec: { ...rec, [key]: e.target.value } });
      Object.assign(g, {
        panel: true,
        back,
        title: `${back ? 'Remove' : l.kind === 'service' ? 'Record service' : 'Record goods'}: ${l.item}`,
        sub: `${x.id}, ${x.vendor}. ${num(l.received)} of ${units(l.ordered, l.unit)} ${l.kind === 'service' ? 'done' : 'received'} so far.`,
        ask: `${back ? 'Quantity to remove' : l.kind === 'service' ? 'Quantity completed' : 'Quantity received'}`,
        q: rec.q,
        why: rec.why,
        setQ: put('q'),
        setWhy: put('why'),
        save: () => this.receive(),
        cancel: () => this.setState({ rec: null, error: '' }),
        button: `${back ? 'Remove' : l.kind === 'service' ? 'Record' : 'Record'}${n > 0 ? ` ${units(n, l.unit)}` : ''}`,
        next: back
          ? late(x) && taken(l) > 0 && n <= l.received && l.received - n < taken(l)
            ? 'An accepted invoice depends on these, so it will go back on hold. The original entry stays in the activity log.'
            : 'The original entry stays in the activity log.'
          : inv
            ? n >= asks(l) - l.received && n <= left
              ? `This is what the ${money(inv.total, x.cur)} invoice is waiting for. It will be checked again straight away.`
              : `The ${money(inv.total, x.cur)} invoice needs ${units(asks(l) - l.received, l.unit)}, so it will keep waiting.`
            : 'It will be recorded under your name, with today’s date.',
      });
    }
    const dark = this.state.theme === 'dark';
    const out = {
      admin,
      menu,
      me: PEOPLE.find((u) => u.id === who),
      meLabel: `Signed in as ${PEOPLE.find((u) => u.id === who).name}. Open menu`,
      toggleMenu: () => this.setState({ menu: !menu }),
      canRaise: admin || who === 'arjun',
      canEdit: admin && !!p && p.g !== 'done',
      editNote: !p || draft ? '' : p.g === 'done' ? 'This order is complete, so it can’t be edited.' : admin ? '' : 'View only. Orders can be edited only by Admin.',
      sheet,
      totals,
      editing: !!draft,
      viewing: !draft,
      ring: draft ? '0 0 0 3px var(--go)' : 'none',
      error: this.state.error,
      startEdit: () => this.setState({ draft: toDraft(p), error: '' }),
      cancel: () => this.setState({ draft: null, error: '' }),
      save: () => this.save(),
      addItem: () =>
        this.setState({ error: '', draft: [...draft, { k: 100 + draft.length + Math.max(...draft.map((d) => d.k)), item: '', unit: 'pc', tx: p.lines[0].tx, q: '', p: '' }] }),
      theme: this.state.theme,
      flip: () => this.paint(dark ? 'light' : 'dark'),
      flipLabel: dark ? 'Switch to light mode' : 'Switch to dark mode',
      flipIcon: dark
        ? 'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 3v1.5M12 19.5V21M3 12h1.5M19.5 12H21M5.6 5.6l1.1 1.1M17.3 17.3l1.1 1.1M5.6 18.4l1.1-1.1M17.3 6.7l1.1-1.1'
        : 'M20 14.5A8.2 8.2 0 0 1 9.5 4a8.2 8.2 0 1 0 10.5 10.5z',
      showList: view === 'orders' && !p && !form,
      showOrder: !!p && !form,
      showNew: view === 'orders' && !!form,
      showReceived: view === 'received',
      showInvoice: view === 'invoice',
      v: this.invoicePage(),
      iv: this.invoicesPage(),
      h: this.homePage(),
      ib: this.inboxPage(),
      vn: this.vendorsPage(),
      st: this.settingsPage(),
      lg: this.logPage(),
      si: this.signPage(),
      showApp: view !== 'signin',
      extras: [
        { label: 'Activity log', go: () => this.visit('log') },
        { label: 'Settings', go: () => this.visit('settings') },
        { label: 'Sign out', go: () => this.signOut() },
      ],
      g,
      nav,
      f,
      startNew: () => this.setState({ form: newForm(), open: '', error: '' }),
      create: () => this.create(),
      filters,
      explain,
      rows,
      none: !rows.length,
      query,
      search: (e) => this.setState({ query: e.target.value }),
      o,
      back: () => this.setState({ open: '', draft: null, form: null, error: '' }),
    };
    // Presentation only: one main button, one or two quiet ones, and the rest behind More.
    const S0 = this.state,
      arrow = (on) => (on ? UP : SYM.down),
      V = out.v;
    if (V && V.stages) {
      V.stages = V.stages.map((k, n) => ({
        ...k,
        short: SHORT[n],
        sym: SYM[STEPSYM[n]],
        tint: k.todo || k.color === 'var(--idle)' ? 'var(--idle)' : k.active ? 'var(--go)' : k.color,
        edge: k.todo || k.color === 'var(--idle)' ? 'var(--line)' : k.active ? 'transparent' : k.color,
      }));
      const acts = dress([...(V.acts || []), ...(V.canFix ? [btnOf('Correct AI reading', V.fixIt)] : [])]),
        spare = acts.length > 3 ? 2 : 3;
      Object.assign(V, {
        first: acts.slice(0, 1),
        second: acts.slice(1, spare),
        extra: acts.slice(spare),
        buttons: !V.form && acts.length > 0,
        showMore: S0.moreActs,
        moreLabel: S0.moreActs ? 'Fewer options' : 'More options',
        flipMore: () => this.setState({ moreActs: !S0.moreActs }),
        formActs: dress(V.formActs),
        steps: V.running || S0.steps,
        stepsLabel: S0.steps ? 'Hide check results' : 'Show check results',
        stepsArrow: arrow(S0.steps),
        flipSteps: () => this.setState({ steps: !S0.steps }),
      });
    }
    const inv = ORDERS.flatMap((x) => x.invoices).concat(
        S0.strays.map((x) => x.i),
        S0.loose.map((x) => x.i),
      ),
      pays = ['asha', 'meera', 'admin'].includes(who);
    Object.assign(nav, {
      invoices: () => this.visit('invoices'),
      inbox: () => this.openInbox(),
      inboxNow: view === 'inbox' ? 'page' : undefined,
      invoicesNow: ['invoice', 'invoices', 'add', 'pay'].includes(view) ? 'page' : undefined,
      todo: pays ? inv.filter((x) => ['attention', 'approve'].includes(this.invoicePage(x.no).group)).length : 0,
      dueMine: pays ? 0 : dueAll.filter(({ l }) => mayRecord(who, l)).length,
    });
    if (out.vn.acts) out.vn.acts = dress(out.vn.acts);
    if (out.vn.formActs) out.vn.formActs = dress(out.vn.formActs);
    if (out.st.show)
      Object.assign(out.st, {
        acts: dress(out.st.acts),
        resetActs: dress(out.st.resetActs),
        knob2: out.st.auto === true || out.st.auto === 'true' ? '28px' : '4px',
        some: S0.allCur ? out.st.rows : out.st.rows.slice(0, 3),
        allCur: S0.allCur,
        curLabel: S0.allCur ? 'Show fewer currencies' : `Show all ${out.st.rows.length} currencies`,
        curArrow: arrow(S0.allCur),
        flipCur: () => this.setState({ allCur: !S0.allCur }),
      });
    if (out.ib.show) Object.assign(out.ib, { acts: dress(out.ib.acts), more: S0.mailMore, arrow: arrow(S0.mailMore), flip: () => this.setState({ mailMore: !S0.mailMore }) });
    if (out.lg.show) out.lg.rows = out.lg.rows.map((x) => ({ ...x, low: x.what[0].toLowerCase() + x.what.slice(1) }));
    Object.assign(out, {
      frameKind: S0.slim ? 'slim' : '',
      menuOpen: !S0.slim,
      foldLabel: S0.slim ? 'Expand menu' : 'Collapse menu',
      fold: () => {
        try {
          localStorage.setItem('menu', S0.slim ? 'open' : 'collapsed');
        } catch (e) {
          /* private window: just for now */
        }
        this.setState({ slim: !S0.slim });
      },
    });
    out.extras = out.extras.map((x, k) => ({ ...x, sym: SYM[['log', 'gear', 'out'][k]] }));
    out.noneText = rows.length ? '' : q ? 'No orders match your search.' : 'Nothing here right now.';
    out.toast = S0.toast;
    return out;
  }
  // ---- Talking to the server. It decides everything; the page only shows it.
  async ask(url, body) {
    try {
      const form = body instanceof FormData,
        r = await fetch(url, body === undefined ? {} : { method: 'POST', body: form ? body : JSON.stringify(body), headers: form ? {} : { 'Content-Type': 'application/json' } });
      let got = {};
      try {
        got = await r.json();
      } catch (e) {
        got = { detail: 'The app gave no answer. Try again.' };
      }
      if (r.status === 401 && url !== '/api/signin' && this.state.view !== 'signin')
        this.setState({ view: 'signin', su: this.state.who, sp: '', error: 'You were signed out. Sign in again.', menu: false });
      if (!r.ok && typeof got.detail !== 'string') got = { detail: 'Something in that form isn’t right. Check it and try again.' };
      return { ok: r.ok, body: got };
    } catch (e) {
      return { ok: false, body: { detail: 'The app can’t be reached. Check your connection and try again.' } };
    }
  }
  // Does one action, then shows how everything stands afterwards.
  async send(name, body, then = {}) {
    if (this.state.busy) return null;
    this.setState({ busy: true, error: '' });
    const got = await this.ask(`/api/do/${name}`, body);
    if (!got.ok) {
      await this.load();
      this.setState({ busy: false, error: got.body.detail });
      return null;
    }
    await this.load(true);
    const said = DONE[name] && DONE[name](body),
      about = got.body.no || body.no || got.body.id || body.id || got.body.name || body.name;
    if (said) {
      clearTimeout(this.fade);
      this.fade = setTimeout(() => this.setState({ toast: '' }), 4500);
    }
    this.setState({ busy: false, error: '', ...(said ? { toast: about ? `${said}: ${about}` : said } : {}), ...(typeof then === 'function' ? then(got.body) : then) });
    return got.body;
  }
  async load(force) {
    const got = await this.ask(`/api/state?v=${force || !this.state.v ? -1 : this.state.v}`);
    if (got.ok && got.body.orders) this.setState(got.body);
    return got.ok;
  }
  async poll() {
    if (this.state.view !== 'signin' && !document.hidden && !this.state.busy) await this.load();
    setTimeout(() => this.poll(), this.state.jobs.some((j) => !j.done) ? 900 : 2500);
  }
  copy(t) {
    try {
      navigator.clipboard.writeText(t).catch(() => {});
    } catch (e) {
      /* the text stays on screen to copy by hand */
    }
  }
  paint(theme) {
    try {
      localStorage.setItem('theme', theme);
    } catch (e) {
      /* private window: just for now */
    }
    this.setState({ theme });
  }
  async signIn(who, password) {
    if (this.state.busy) return;
    if (!who.trim()) {
      this.setState({ error: 'Enter your username.' });
      return;
    }
    this.setState({ busy: true, error: '' });
    const got = await this.ask('/api/signin', { who, password });
    if (!got.ok) {
      this.setState({ busy: false, error: got.body.detail, sp: '' });
      return;
    }
    await this.load(true);
    this.setState({ busy: false });
    this.visit('home', { su: '', sp: '' });
  }
  async signOut() {
    await this.ask('/api/signout', {});
    this.visit('signin', { su: '', sp: '' });
  }

  // ---- The address bar, so Back and refresh work
  spot() {
    const { view, inv, open, ven, job } = this.state;
    return view === 'signin'
      ? '#signin'
      : `#${view}${view === 'invoice' && inv ? `/${encodeURIComponent(inv)}` : view === 'invoice' && job ? `/job/${job}` : view === 'orders' && open ? `/${open}` : view === 'vendors' && ven ? `/${encodeURIComponent(ven)}` : ''}`;
  }
  goTo(hash) {
    const [view, id, more] = hash.replace(/^#/, '').split('/'),
      known = ['home', 'invoices', 'invoice', 'orders', 'received', 'vendors', 'inbox', 'add', 'pay', 'settings', 'log'],
      to = known.includes(view) ? view : 'home',
      name = decodeURIComponent(id || '');
    if (to === 'invoice') {
      if (id === 'job' && more) {
        this.watch(more);
        return;
      }
      if (!this.home(name).i) {
        this.visit('invoices');
        return;
      }
      this.visit('invoice', { inv: name, from: 'invoices' });
      return;
    }
    this.visit(to, to === 'orders' ? { open: name } : to === 'vendors' ? { ven: name } : {});
  }
  setState(patch, after) {
    Object.assign(this.state, patch);
    if (!this.waiting) {
      this.waiting = true;
      queueMicrotask(() => {
        this.waiting = false;
        this.draw();
      });
    }
    if (after) after();
  }
  draw() {
    if (!this.state.ready) return;
    const at = this.spot(),
      moved = this.shown !== undefined && at !== this.shown;
    render(this.root, this.screen, this.renderVals());
    document.documentElement.className = this.state.theme;
    if (at !== this.shown) {
      if (this.back) this.back = false;
      else if (this.shown === undefined || (this.shown || '').includes('/job/')) history.replaceState(null, '', at);
      else history.pushState(null, '', at);
      this.shown = at;
      if (moved) window.scrollTo(0, 0);
    }
  }
  async start() {
    const page = document.createElement('div'),
      t = document.createElement('template');
    t.innerHTML = await (await fetch('/static/screens.html')).text();
    this.screen = t;
    this.root = document.getElementById('app');
    const got = await this.ask('/api/hello');
    if (!got.ok) {
      page.textContent = got.body.detail;
      page.style.cssText = 'padding:40px;max-width:40em;font:18px/1.5 sans-serif';
      this.root.replaceChildren(page);
      return;
    }
    window.addEventListener('popstate', () => {
      this.back = true;
      if (this.state.view === 'signin') {
        this.shown = this.spot();
        return;
      }
      this.shown = null;
      this.goTo(window.location.hash);
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && this.state.menu) this.setState({ menu: false });
    });
    document.addEventListener('click', (e) => {
      if (this.state.menu && !e.target.closest('header')) this.setState({ menu: false });
    });
    this.state.locked = got.body.locked;
    const wanted = window.location.hash || '#home',
      known = got.body.me && (await this.load(true));
    this.state.ready = true;
    if (known) this.goTo(wanted);
    else this.setState({ view: 'signin' });
    this.poll();
  }
}
app = new App();
app.start();
