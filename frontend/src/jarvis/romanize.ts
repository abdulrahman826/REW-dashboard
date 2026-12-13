/**
 * Hindi script -> Hindi in English letters, the form the command rules read. Speech recognition writes Hindi (and
 * spoken Urdu) this way. Command words are looked up; anything else, mostly names, is spelled out sound by sound.
 * A name spelled differently from the records is then asked about ("Did you mean Ahmed?"), never assumed.
 *
 * ponytail: a fixed word list and simple spelling rules; add a word here when JARVIS misreads one.
 */
const WORDS = new Map(
  (
    'का:ka के:ke की:ki को:ko से:se ने:ne में:mein पर:par है:hai हैं:hain क्या:kya कितना:kitna कितने:kitne ' +
    'कितनी:kitni किसका:kis किस:kis कौन:kaun सब:sab सबका:sabka लिए:liye लिये:liye दिए:diye दिये:diye दिया:diya ' +
    'मिला:mila मिले:mile लिया:liya जमा:jama किया:kiya किए:kiye करो:karo कर:kar दो:do बनाओ:banao बना:bana ' +
    'जोड़ो:jodo डालो:daalo निकालो:nikalo घटाओ:ghatao बढ़ाओ:badhao कम:kam दिखाओ:dikhao बताओ:batao हाँ:haan हां:haan ' +
    'नहीं:nahi नही:nahi मत:mat रहने:rehne आज:aaj नया:naya महीने:mahine इस:is हे:hey जार्विस:jarvis जारविस:jarvis ' +
    'बैलेंस:balance बेलेंस:balance बकाया:bakaya बाकी:baki उधार:udhar हिसाब:hisaab रुपये:rupees रुपए:rupees ' +
    'रुपया:rupees सौ:sau हज़ार:hazaar हजार:hazaar लाख:lakh कन्फर्म:confirm कंफर्म:confirm कनफर्म:confirm ' +
    'कैंसल:cancel कैंसिल:cancel ऑर्डर:order आर्डर:order ऑर्डर्स:orders स्टॉक:stock स्टाक:stock शीट:sheet ' +
    'शीट्स:sheets एमएम:mm एमएस:ms एसएस:ss जीआई:gi स्टील:steel पेंडिंग:pending क्रेडिट:credit एडवांस:advance ' +
    'प्रॉफिट:profit मुनाफा:munafa कैश:cash यूपीआई:upi बैंक:bank चेक:check फोन:phone फ़ोन:phone पे:pe कस्टमर:customer'
  )
    .normalize('NFD')
    .split(' ')
    .map((pair) => pair.split(':') as [string, string]),
);

const CONSONANTS: Record<string, string> = {
  क: 'k',
  ख: 'kh',
  ग: 'g',
  घ: 'gh',
  ङ: 'n',
  च: 'ch',
  छ: 'chh',
  ज: 'j',
  झ: 'jh',
  ञ: 'n',
  ट: 't',
  ठ: 'th',
  ड: 'd',
  ढ: 'dh',
  ण: 'n',
  त: 't',
  थ: 'th',
  द: 'd',
  ध: 'dh',
  न: 'n',
  प: 'p',
  फ: 'ph',
  ब: 'b',
  भ: 'bh',
  म: 'm',
  य: 'y',
  र: 'r',
  ल: 'l',
  व: 'v',
  श: 'sh',
  ष: 'sh',
  स: 's',
  ह: 'h',
  ळ: 'l',
};
/** the dot under a letter, used for the sounds Urdu and English brought in */
const DOTTED: Record<string, string> = { क: 'q', ख: 'kh', ग: 'g', ज: 'z', फ: 'f', ड: 'r', ढ: 'rh' };
const VOWELS: Record<string, string> = {
  अ: 'a',
  आ: 'a',
  इ: 'i',
  ई: 'i',
  उ: 'u',
  ऊ: 'u',
  ऋ: 'ri',
  ए: 'e',
  ऐ: 'ai',
  ओ: 'o',
  औ: 'au',
  ऑ: 'o',
  ऍ: 'e',
};
const SIGNS: Record<string, string> = {
  'ा': 'a',
  'ि': 'i',
  'ी': 'i',
  'ु': 'u',
  'ू': 'u',
  'ृ': 'ri',
  'े': 'e',
  'ै': 'ai',
  'ो': 'o',
  'ौ': 'au',
  'ॉ': 'o',
  'ॅ': 'e',
};
const NUKTA = '़';
const VIRAMA = '्';

function spell(word: string): string {
  const letters = [...word];
  let out = '';
  for (let i = 0; i < letters.length; i++) {
    const letter = letters[i]!;
    const consonant = CONSONANTS[letter];
    if (consonant) {
      const dotted = letters[i + 1] === NUKTA;
      if (dotted) i++;
      out += dotted ? (DOTTED[letter] ?? consonant) : consonant;
      const next = letters[i + 1];
      if (next === VIRAMA) i++;
      else if (next !== undefined && next in SIGNS) {
        out += SIGNS[next];
        i++;
      } else if (next !== undefined) out += 'A'; // the unwritten vowel; dropped at the end of a word
    } else if (letter === 'ं' || letter === 'ँ') out += 'n';
    else out += VOWELS[letter] ?? '';
  }
  // Hindi also leaves it unsaid between a vowel-consonant and a consonant-vowel: "ahAmad" is said "ahmad"
  return out.replace(/(?<=[aeiouA][b-df-hj-np-tv-z])A(?=[b-df-hj-np-tv-z][aeiouA])/g, '').replace(/A/g, 'a');
}

export function romanize(text: string): string {
  if (!/[ऀ-ॿ]/.test(text)) return text;
  return text
    .normalize('NFD')
    .replace(/[०-९]/g, (digit) => String(digit.codePointAt(0)! - 0x966))
    .replace(/[ऀ-ॣ॰-ॿ]+/g, (word) => WORDS.get(word) ?? spell(word));
}
