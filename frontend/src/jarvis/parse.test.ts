import { describe, expect, it } from 'vitest';
import { parseCommand } from './parse';

describe('customer questions', () => {
  it.each([
    ["What is Ahmed's outstanding balance?", { kind: 'balance', name: 'ahmed' }],
    ['Ahmed ka balance kitna hai?', { kind: 'balance', name: 'ahmed' }],
    ['how much does Ahmed Khan owe', { kind: 'balance', name: 'ahmed khan' }],
    ['Balance of Khan and Sons', { kind: 'balance', name: 'khan and sons' }],
    ['Hey Jarvis, Ahmed ka kitna baki hai', { kind: 'balance', name: 'ahmed' }],
    ['Does Ahmed have any credit?', { kind: 'credit', name: 'ahmed' }],
    ["Show Mohammed's details.", { kind: 'customer', name: 'mohammed' }],
    ['search customer Ahmed', { kind: 'customer', name: 'ahmed' }],
    ["Show Ahmed's orders", { kind: 'customerOrders', name: 'ahmed' }],
    ['what is the outstanding balance', { kind: 'balance', name: '' }],
    ['Khan Steel Suppliers balance', { kind: 'balance', name: 'khan steel suppliers' }],
  ])('%s', (text, intent) => {
    expect(parseCommand(text)).toEqual(intent);
  });

  it.each(['Who owes us money?', 'show all dues', 'total outstanding', 'sabka baki dikhao'])(
    '"%s" asks for everyone who owes',
    (text) => {
      expect(parseCommand(text)).toEqual({ kind: 'dues' });
    },
  );
});

describe('order questions', () => {
  it.each([
    'Show order 128.',
    'Order 128 complete hua?',
    'is order #128 completed',
    'order no 128 status',
    '#128',
  ])('"%s" is about order 128', (text) => {
    expect(parseCommand(text)).toEqual({ kind: 'order', orderNo: 128 });
  });

  it("today's orders, in English and Hinglish", () => {
    expect(parseCommand("What are today's orders?")).toEqual({ kind: 'todayOrders' });
    expect(parseCommand('aaj ke order dikhao')).toEqual({ kind: 'todayOrders' });
  });

  it('orders by stage', () => {
    expect(parseCommand('show pending orders')).toEqual({ kind: 'ordersByStage', stage: 'pending' });
    expect(parseCommand('orders in progress')).toEqual({ kind: 'ordersByStage', stage: 'in_progress' });
  });
});

describe('stock questions', () => {
  it.each([
    ['How many MS sheets are available?', { kind: 'stock', thickness: null, words: ['ms'] }],
    ['Check stainless steel stock.', { kind: 'stock', thickness: null, words: ['stainless', 'steel'] }],
    ['2 mm ka stock kitna hai?', { kind: 'stock', thickness: 2, words: [] }],
    ['1.6mm SS sheets', { kind: 'stock', thickness: 1.6, words: ['ss'] }],
    ['how many titanium sheets do we have', { kind: 'stock', thickness: null, words: ['titanium'] }],
  ])('%s', (text, intent) => {
    expect(parseCommand(text)).toEqual(intent);
  });
});

describe('money received from a customer', () => {
  it.each([
    'Ahmed paid 5000',
    'Ahmed ne 5000 diye',
    'Ahmed ne 5,000 rupaye jama kiye hai',
    'Record that we received ₹5,000 from Ahmed.',
    'received 5000 from Ahmed',
    'record a payment of 5000 from Ahmed',
    'add payment 5000 for Ahmed',
    'Ahmed se 5000 le liye',
    '5000 rupees mila Ahmed se',
    'Ahmed ka 5000 jama karo',
  ])('%s', (text) => {
    expect(parseCommand(text)).toEqual({
      kind: 'payment',
      name: 'ahmed',
      amount: 5000,
      orderNo: null,
      mode: null,
    });
  });

  it('takes an order number and how it was paid', () => {
    expect(parseCommand('Ahmed paid 2000 cash for order 12')).toEqual({
      kind: 'payment',
      name: 'ahmed',
      amount: 2000,
      orderNo: 12,
      mode: 'cash',
    });
    expect(parseCommand('received 750 from Ravi Traders by UPI')).toMatchObject({
      name: 'ravi traders',
      mode: 'upi',
    });
  });

  it('asks who when no one is named', () => {
    expect(parseCommand('Record that we received ₹5,000 from this customer.')).toMatchObject({
      kind: 'payment',
      name: '',
      amount: 5000,
    });
  });

  it.each([
    'we paid 5000',
    'we paid Ahmed 5000',
    'paid 5000 to Ahmed',
    'Ahmed ko 5000 diye',
    'humne Ahmed ko 5000 diye',
    'hum ne 5000 diye',
    'Ahmed ne 5000 nahi diye',
    'did Ahmed pay 5000',
    'kya Ahmed ne 5000 diye',
    'Ahmed paid 5 hazar',
    'Ahmed paid 5k',
    'Ahmed paid 99.50',
    'Ahmed paid 0',
    'salary 5000 paid',
    'add 5000 for Ahmed',
    '5000 for Ahmed',
  ])('"%s" is never read as money received', (text) => {
    expect(parseCommand(text).kind).not.toBe('payment');
  });

  it('says why a figure in words is not accepted', () => {
    expect(parseCommand('Ahmed paid 5 hazar')).toEqual({
      kind: 'refused',
      why: 'Write the amount in full figures, for example 5000.',
    });
  });
});

describe('stock changes', () => {
  it.each([
    ['add 5 sheets to stock', 'plus', 5, null, []],
    ['add 5 sheets of 2 mm MS to stock', 'plus', 5, 2, ['ms']],
    ['stock mein 10 sheet jod do', 'plus', 10, null, []],
    ['remove 2 sheets', 'minus', 2, null, []],
    ['MS ki 5 sheet stock se nikalo', 'minus', 5, null, ['ms']],
    ['deduct 3 stainless sheets 2mm', 'minus', 3, 2, ['stainless']],
  ])('%s', (text, direction, qty, thickness, material) => {
    expect(parseCommand(text)).toEqual({
      kind: 'stockChange',
      direction,
      qty,
      thickness,
      words: material,
    });
  });

  it.each([
    'add sheets to stock',
    'add 5 sheets 96 x 48 to stock',
    'delete 2 sheets',
    '5 sheet stock mein mat jodo',
    'stock se 2 sheet nahi nikalo',
  ])('"%s" is refused rather than guessed', (text) => {
    expect(parseCommand(text).kind).toBe('refused');
  });
});

describe('new orders', () => {
  it.each([
    'Jarvis, create an order for Ahmed.',
    'new order for Ahmed',
    'Ahmed ke liye order banao',
    'Ahmed ko 2 sheet ka order likhna hai',
    'make a new order for Ahmed 4 pieces 2 mm',
  ])('%s', (text) => {
    expect(parseCommand(text)).toEqual({ kind: 'newOrder', name: 'ahmed' });
  });

  it('without a name', () => {
    expect(parseCommand('new order')).toEqual({ kind: 'newOrder', name: '' });
  });
});

describe('every other change is refused', () => {
  it.each([
    'Mark order 128 as completed.',
    'order 128 complete karo',
    'please cancel order 128',
    'can you delete customer Ahmed',
    'stock adjust karo',
    'start order 128',
    'void the last payment',
    'edit order 12',
    'refund 500 to Ahmed',
  ])('%s', (text) => {
    expect(parseCommand(text).kind).toBe('refused');
  });

  it('a question about something already done is not a command', () => {
    expect(parseCommand('order 128 cancel hua?').kind).toBe('order');
    expect(parseCommand('stock check karo').kind).toBe('stock');
    expect(parseCommand('New Light Traders balance')).toEqual({ kind: 'balance', name: 'new light traders' });
  });
});

describe('everyday phrasings', () => {
  it('new and latest orders are not a customer name', () => {
    expect(parseCommand('new orders today')).toEqual({ kind: 'todayOrders' });
    expect(parseCommand('Ahmed ka naya order')).toEqual({ kind: 'customerOrders', name: 'ahmed' });
  });

  it.each(['low stock', 'kaunsa stock kam hai'])('"%s" asks what is running low', (text) => {
    expect(parseCommand(text)).toEqual({ kind: 'lowStock' });
  });
});

describe('profit', () => {
  it.each([
    ['what was the profit today?', 'today'],
    ['show profit', 'today'],
    ['aaj ka profit kitna hai', 'today'],
    ['aaj kitna kamaya', 'today'],
    ['profit this month', 'month'],
    ['is mahine ka munafa', 'month'],
  ])('%s', (text, period) => {
    expect(parseCommand(text)).toEqual({ kind: 'profit', period });
  });

  it.each([
    'profit last month',
    'profit yesterday',
    'profit this year',
    'profit on order 12',
    'profit from Ahmed',
    'net profit today',
  ])('"%s" is not answered with a different figure', (text) => {
    expect(parseCommand(text)).toEqual({ kind: 'unknown' });
  });

  it('a customer with such a word in the name is still a customer', () => {
    expect(parseCommand('Profit Traders balance')).toEqual({ kind: 'balance', name: 'profit traders' });
  });
});

describe('outside what JARVIS can do', () => {
  it.each(['what is the weather', "show today's payments", 'open the reports', 'Ahmed'])('%s', (text) => {
    expect(parseCommand(text)).toEqual({ kind: 'unknown' });
  });

  it('asking for help', () => {
    expect(parseCommand('help')).toEqual({ kind: 'help' });
    expect(parseCommand('  ')).toEqual({ kind: 'help' });
  });
});

describe('a minus sign is never dropped', () => {
  it.each([
    'Bilal paid -500',
    'Bilal paid ₹-500',
    'Bilal paid -₹500',
    'received \u2212500 from Bilal',
    'add -5 sheets 2 mm MS',
  ])('refuses "%s"', (said) => {
    expect(parseCommand(said)).toEqual({
      kind: 'refused',
      why: 'Say the number without a minus sign, for example 5000.',
    });
  });
  it('still reads the Indian way of writing an amount', () => {
    expect(parseCommand('Bilal paid 500/-')).toMatchObject({ kind: 'payment', amount: 500 });
    expect(parseCommand('Bilal paid 5,000')).toMatchObject({ kind: 'payment', amount: 5000 });
  });
});
