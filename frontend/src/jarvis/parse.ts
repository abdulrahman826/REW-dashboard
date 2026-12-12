/**
 * Text -> intent, by fixed rules (English and Hindi/Urdu written in English letters). No model, no network.
 * It only names what was asked; it can neither read nor write data. A later speech service feeds transcripts here
 * through `respond` in ./assistant, the same way the text box does.
 *
 * ponytail: keyword rules with a known ceiling: Devanagari and Urdu script, and free phrasing, come out as
 * `unknown`. A small local model could map those onto the same Intent type later.
 */

export type Stage = 'pending' | 'in_progress' | 'completed' | 'cancelled';
export type CustomerQuestion = 'balance' | 'credit' | 'customer' | 'customerOrders';

export type Intent =
  | { kind: CustomerQuestion; name: string } // name '' = not said yet
  | { kind: 'dues' }
  | { kind: 'lowStock' }
  | { kind: 'profit'; period: 'today' | 'month' }
  | { kind: 'order'; orderNo: number }
  | { kind: 'todayOrders' }
  | { kind: 'ordersByStage'; stage: Stage }
  | { kind: 'stock'; thickness: number | null; words: string[] } // words = what is left to name a material
  | { kind: 'refused' }
  | { kind: 'help' }
  | { kind: 'unknown' };

/** Lower case, no punctuation, "Ahmed's" -> "ahmed", "2mm" -> "2 mm". Customer names are compared this way too. */
export function normalize(text: string): string {
  return text
    .toLowerCase()
    .replace(/[’']s\b/g, ' ')
    .replace(/\bm\.\s?s\.?/g, 'ms ')
    .replace(/\bs\.\s?s\.?/g, 'ss ')
    .replace(/(\d),(?=\d)/g, '$1')
    .replace(/(\d)\s*mm\b/g, '$1 mm')
    .replace(/[^\p{L}\p{M}\p{N}.#₹ ]+/gu, ' ')
    .replace(/(?<!\d)\.|\.(?!\d)/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

const words = (list: string) => new Set(list.split(' '));

/** Words around a name that are not part of it. Trimmed from both ENDS only, so "Khan and Sons" survives. */
const FILLER = words(
  'a an the of for to from is are was do does did have has had any some me my our we us i that this it his her their ' +
    'show tell give get check search find open lookup look up view see what how much many who which please pls and on ' +
    'in with customer customers client party balance balances outstanding due dues owe owes owed pending amount money ' +
    'credit advance details detail info information phone number contact profile address place order orders status ' +
    'today todays current now left remaining all total kya hai hain ha ka ke ki ko se ne kitna kitne kitni batao bata ' +
    'dikhao dikha de dena lena baki baaki bakaya udhar udhaar hisab hisaab paisa paise rupaye rupay aaj wala wale wali ' +
    'mein par pe zara karo kar kijiye dhundo dhoondo everyone sab sabka kis kaun list',
);
/** Also not a material name, in a stock question. */
const STOCK_FILLER = words(
  'stock inventory sheet sheets material materials mm thickness available quantity qty pada padi pade bacha bache ' +
    'bachi hamare paas there offcut offcuts piece pieces count item items',
);
/** Screens JARVIS does not read. A "name" made only of these words is not a customer. */
const OTHER_TOPICS = words(
  'payment payments expense expenses salary salaries wages profit margin report reports supplier suppliers worker ' +
    'workers estimate estimates quotation quotations scrap backup backups drawing drawings finance sales rate rates',
);

const HINGLISH_COMMAND =
  /\b(karo|kar do|kardo|kar dijiye|karna hai|karni hai|banao|bana do|banado|likho|likh do|daalo|dalo|daal do|dal do|hatao|hata do|mitao|mita do|badlo|badal do|jodo|jod do|likhna|likhni|banana hai|banani hai|nikalo|nikal do|ghatao|ghata do|badhao|badha do)\b/;
const LEADING_COMMAND =
  /^(?:(?:please|pls|can you|could you|will you|i want to|i need to|need to|let us|lets) )*(?:create|add|make|record|enter|register|delete|remove|cancel|void|update|change|edit|mark|set|adjust|deduct|reduce|increase|issue|start|finish|complete|save|send|merge|refund|pay|receive|received|book|rename|apply|restore|close|new (?:order|customer|payment|estimate|bill))\b/;
const ASKING = /\b(hua|hui|hue|ho gaya|ho gya|hogaya|is|was|has|did|kya)\b/;

function isCommandToChange(s: string): boolean {
  // "stock check karo" asks to look, not to change
  const rest = s.replace(/\b(check|search|find|look|dekh|pata) (karo|kar do|kardo|kijiye|kare)\b/g, ' ');
  if (HINGLISH_COMMAND.test(rest) || LEADING_COMMAND.test(rest)) return true;
  if (/\b(delete|remove|cancel)\b/.test(rest) && !ASKING.test(rest)) return true;
  if (/\bmark\b.*\b(complete|completed|done|paid)\b/.test(rest)) return true;
  // money handed over: "Ahmed paid 5000", "Ahmed ne 5000 diye"
  const handed = /\b(received|paid|gave|diye|diya|jama|mila|mile|le liya|le liye)\b/;
  return /\d/.test(rest) && handed.test(rest) && !ASKING.test(rest);
}

/** The words left after trimming filler from both ends. */
function nameIn(s: string): string {
  const parts = s.split(' ').filter((w) => w !== '');
  while (parts.length && FILLER.has(parts[0]!)) parts.shift();
  while (parts.length && FILLER.has(parts[parts.length - 1]!)) parts.pop();
  return parts.join(' ');
}

/**
 * The one profit figure there is to give: today or this month, for the whole shop. Any other word (a customer, an
 * order, last month, net) means a different question, which must not be answered with this number.
 */
const PROFIT_WORD = /\b(profit|margin|munafa|munaafa|faida|fayda|kamai|kamaya)\b/;
const PROFIT_PHRASE = words(
  'profit margin munafa munaafa faida fayda kamai kamaya this month mahine mahina is iss made make we did earn ' +
    'earned hua hui our shop so far total',
);
function profitIntent(s: string): Intent {
  const extra = s.split(' ').some((w) => !FILLER.has(w) && !PROFIT_PHRASE.has(w));
  if (extra) return { kind: 'unknown' };
  return { kind: 'profit', period: /\b(month|mahine|mahina)\b/.test(s) ? 'month' : 'today' };
}

const onlyTopics = (name: string) => name !== '' && name.split(' ').every((w) => OTHER_TOPICS.has(w));

function customerIntent(kind: CustomerQuestion, name: string): Intent {
  return onlyTopics(name) ? { kind: 'unknown' } : { kind, name };
}

export function parseCommand(text: string): Intent {
  const s = normalize(text).replace(/^(hey |ok |okay )?jarvis\b ?/, '');
  if (s === '' || /^(help|what can you do|commands|madad|hi|hello|namaste|salam)$/.test(s))
    return { kind: 'help' };
  if (isCommandToChange(s)) return { kind: 'refused' };

  // a customer may have such a word in their name, so a balance or credit question goes first
  if (PROFIT_WORD.test(s) && !/\b(balance|outstanding|dues?|baki|credit)\b/.test(s)) return profitIntent(s);

  const numbered =
    /\borders? (?:(?:no|number|num) )?#? ?(\d{1,9})\b(?! mm)/.exec(s) ?? /(?:^| )# ?(\d{1,9})\b/.exec(s);
  if (numbered) return { kind: 'order', orderNo: Number(numbered[1]) };

  const orders = /\borders?\b/.test(s);
  const name = nameIn(s);
  if (
    /\b(balances?|outstanding|dues?|owes?|owed|baki|baaki|bakaya|udhar|udhaar|hisab|hisaab|lena|dena)\b/.test(
      s,
    )
  ) {
    const who = nameIn(s.replace(/\bpayments?\b/g, ' '));
    if (who === '' && /\b(all|everyone|sab|sabka|total|who|kis|kaun|balances|dues)\b/.test(s))
      return { kind: 'dues' };
    return customerIntent('balance', who);
  }
  if (/\b(credit|advance)\b/.test(s))
    return customerIntent('credit', nameIn(s.replace(/\bpayments?\b/g, ' ')));
  if (orders) {
    const stage: Stage | null = /\bpending\b/.test(s)
      ? 'pending'
      : /\bin progress\b/.test(s)
        ? 'in_progress'
        : /\bcompleted?\b/.test(s)
          ? 'completed'
          : /\bcancelled\b/.test(s)
            ? 'cancelled'
            : null;
    let rest = nameIn(
      s.replace(/\b(pending|in progress|completed?|cancelled|naya|naye|latest|recent)\b/g, ' '),
    );
    if (rest === 'new') rest = ''; // "new orders today", but "New Light Traders orders" is a customer
    if (rest !== '') return customerIntent('customerOrders', rest);
    if (/\b(today|todays|aaj)\b/.test(s)) return { kind: 'todayOrders' };
    if (stage) return { kind: 'ordersByStage', stage };
    return { kind: 'customerOrders', name: '' };
  }
  if (/\b(stock|inventory|sheets?|materials?)\b|\d mm\b/.test(s)) {
    if (/\b(low|kam|khatam)\b/.test(s)) return { kind: 'lowStock' };
    const thickness = /(\d+(?:\.\d+)?) mm\b/.exec(s);
    const material = s
      .split(' ')
      .filter((w) => !FILLER.has(w) && !STOCK_FILLER.has(w) && !/^[\d.#₹]+$/.test(w));
    return { kind: 'stock', thickness: thickness ? Number(thickness[1]) : null, words: material };
  }
  const lookup =
    /\b(details?|info|information|phone|contact|profile|address|customer|customers)\b/.test(s) ||
    /^(search|find|show|open|lookup|look up)\b/.test(s) ||
    /\b(dikhao|batao|dhundo|dhoondo|dikha do|bata do)$/.test(s);
  return lookup ? customerIntent('customer', name) : { kind: 'unknown' };
}
