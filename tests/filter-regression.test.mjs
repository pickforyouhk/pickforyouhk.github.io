// 篩選回歸測試：防靜默放寬再犯。Pick 2026-12-23 規則：
// 價位/地區/菜式/場景/餐段全部硬條件；本地無就顯示「呢區暫時無符合餐廳，試下揀其他區」，
// 唔擴區、唔放寬、唔加其他字、無候選唔扣 quota。
import { readFileSync } from 'node:fs';
const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
let fails = 0;
const check = (name, cond) => { console.log((cond ? 'PASS' : 'FAIL') + ' ' + name); if (!cond) fails++; };
const MSG = '呢區暫時無符合餐廳，試下揀其他區';

check('empty message present', html.includes(MSG));
check('no budget relaxation wording', !/改全港抽選|已放寬菜式|已放寬條件|放寬預算/.test(html));
check('no group <3 rejection (1-2 must show)', !/candidates\.length < 3|pool\.length < 3/.test(html));
check('three-meals no fallback pool', !html.includes('mainFallback'));
check('three-meals returns null on empty', /function pickRestaurantForMealSlot[\s\S]{0,2000}matched\.length === 0\) return null/.test(html));
check('three-meals strict station (no expand-if-empty)', !/stPool\.length > 0\) pool = stPool/.test(html));
check('party eligible pool filters closed/resting/paused', /function partyEligiblePool[\s\S]{0,500}isVerifiedClosedNow/.test(html) && /isDrawTemporarilyExcluded/.test(html));
check('party spin filters eligibility + avoids last winner', html.includes('isPartyCandidateEligible(c)') && html.includes('lastWinnerName'));
check('party no expand-if-empty', !/bySt\.length > 0\) pool = bySt/.test(html));
check('quota refund exists and used on empty', (html.match(/refundGuestQuota/g) || []).length >= 8);
check('price overrides present', html.includes('PFY_PRICE_OVERRIDES') && html.includes('雪下覓炙') && html.includes('鏞記') && /otto\\s\*e\\s\*mezzo/i.test(html) && /outback/i.test(html));
check('swipe street-food consistency', /filterBudgetOccasionState\.swipe\.occasion !== '掃街'/.test(html));
check('ticker uses strict pool (home group)', html.includes('const safeTickerPool = buildStrictBudgetPool'));
check('strict pool has no relaxation return', /function buildStrictBudgetPool[\s\S]{0,800}return \{ pool, relaxed: \[\] \}/.test(html));

// 邏輯模擬：硬篩選唔可以出價位外
const pool = [
  { name: '平', station: '銅鑼灣', price: 135 },
  { name: '貴', station: '銅鑼灣', price: 800 },
  { name: '他區貴', station: '中環', price: 900 },
];
const strict = pool.filter(r => r.station === '銅鑼灣' && r.price >= 720);
check('simulation: $720+ CWB only in-budget local', strict.length === 1 && strict[0].name === '貴');
check('simulation: empty stays empty', pool.filter(r => r.station === '銅鑼灣' && r.price >= 1000).length === 0);

if (fails) { console.error(fails + ' FAILURES'); process.exit(1); }
console.log('ALL PASS');
