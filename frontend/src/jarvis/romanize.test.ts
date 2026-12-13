import { describe, expect, it } from 'vitest';
import { parseCommand } from './parse';
import { romanize } from './romanize';

describe('Hindi script, as speech recognition writes it', () => {
  it.each([
    ['अहमद का बैलेंस कितना है?', { kind: 'balance', name: 'ahmad' }],
    ['अहमद ने 500 रुपये दिए', { kind: 'payment', name: 'ahmad', amount: 500 }],
    ['रफ़ीक से ५०० रुपए मिले', { kind: 'payment', name: 'rafik', amount: 500 }],
    ['रहीम के लिए नया ऑर्डर बनाओ', { kind: 'newOrder', name: 'rahim' }],
    ['5 शीट स्टॉक में जोड़ो', { kind: 'stockChange', direction: 'plus', qty: 5 }],
    ['आज के ऑर्डर', { kind: 'todayOrders' }],
    ['किसका कितना बकाया है', { kind: 'dues' }],
  ])('%s', (said, intent) => {
    expect(parseCommand(said)).toMatchObject(intent);
  });

  it.each(['अहमद को 500 रुपये दिए', 'हमने अहमद से 500 रुपये नहीं लिए'])(
    'does not take "%s" for money received',
    (said) => {
      expect(parseCommand(said).kind).not.toBe('payment');
    },
  );

  it('spells names the way they are usually typed', () => {
    expect(romanize('मोहम्मद रफ़ीक')).toBe('mohammad rafik');
    expect(romanize('शर्मा स्टील')).toBe('sharma steel');
  });

  it('leaves English letters alone', () => {
    expect(romanize('Ahmed paid ₹500, 2 mm.')).toBe('Ahmed paid ₹500, 2 mm.');
  });
});

describe('how speech recognition writes English', () => {
  it.each([
    ['What was the prophet today?', { kind: 'profit', period: 'today' }],
    ['2 millimetre MS stock', { kind: 'stock', thickness: 2, words: ['ms'] }],
    ['Add 5 sheets of 2 millimeters MS to stock.', { kind: 'stockChange', qty: 5, thickness: 2 }],
    ['Add five sheets of 2mm MS to stock.', { kind: 'stockChange', qty: 5, thickness: 2 }],
    ['stock se do sheet nikalo', { kind: 'stockChange', direction: 'minus', qty: 2 }],
    ['पांच शीट स्टॉक में जोड़ो', { kind: 'stockChange', qty: 5 }],
    ['Ahmed paid five hundred rupees', { kind: 'unknown' }],
    // English heard while set to Hindi
    ["Mohamed Rafiq payed 500 rupi's cash.", { kind: 'payment', name: 'mohamed rafiq', amount: 500 }],
    ['Rupi paid 500', { kind: 'payment', name: 'rupi', amount: 500 }],
  ])('%s', (said, intent) => {
    expect(parseCommand(said)).toMatchObject(intent);
  });
});
