# PLAY POINT — Draft rates & prices (NOT applied, approval needed)

Prepared: 2026-11-30 ~13:45 Dhaka; UPDATED ~14:40 Dhaka with the Discount
Coupon Sell section (6 coupons, ids 33–38); UPDATED ~15:40 Dhaka with the
PlayPass Offers section (2 Roblox offers, ids 39–40) + coupon renames
("95% $4" / "95% $10", "Coupon" dropped 15:30 Dhaka). Status: DRAFT ONLY —
nothing was written to the bot DB.
The bot currently shows "Not configured yet" for every Sell country and both Buy
categories, because `product_prices.sell_rate` / `buy_price` are NULL for all 32
products (verified in `data/play_point.db` 2026-11-30 13:44 Dhaka), and the two Buy
categories (id 2 Play Points Accounts, id 3 Card Buy) have zero products.

## Sell rates — what HE pays a seller (goes in `product_prices.sell_rate`, BDT per 1 unit)

Rule used: ~70% of the Bangladesh retail price he can resell the card for.
That leaves ~30% margin and sits near the market buy-back range (Clova pays 78% of
face value for Google Play US / 73% UK, 30 Nov 2026; CardVed takes a 12% fee;
P2P buyers typically pay 70–80% of face value).

| Country | Product id | Currency | Draft sell_rate (BDT / 1 unit) | Example payout |
|---|---|---|---|---|
| 🇺🇸 USA | 1 | USD | **100** | $10 → ৳1,000 · $25 → ৳2,500 · $100 → ৳10,000 |
| 🇬🇧 UK | 2 | GBP | **130** | £10 → ৳1,300 · £25 → ৳3,250 · £50 → ৳6,500 |
| 🇯🇵 Japan | 18 | JPY | **0.65** | ¥1,000 → ৳650 · ¥5,000 → ৳3,250 · ¥10,000 → ৳6,500 |
| 🇭🇰 Hong Kong | 20 | HKD | **12.50** | HK$200 → ৳2,500 · HK$500 → ৳6,250 · HK$1,000 → ৳12,500 |
| 🇸🇦 Saudi Arabia | 27 | SAR | **26** | 20 SAR → ৳520 · 100 SAR → ৳2,600 · 400 SAR → ৳10,400 |
| 🇨🇭 Switzerland | 30 | CHF | **120** | CHF 10 → ৳1,200 · CHF 50 → ৳6,000 · CHF 100 → ৳12,000 |

Anchors (checked 2026-11-30):
- USA is the only solid anchor. BD retail for a US $10 Google Play card:
  AroraShop ৳1,399 (price list updated 28 Nov 2026, https://arorashop.com/card/details/google-play-gift-card),
  Subscriptions Mart BD ৳1,400 (https://subscriptionsmartbd.com/product/google-play-usa-gift-card/),
  Jubaly ৳950 (checked 1 Oct 2026, https://huntergamer.com/google-play-gift-card-bangladesh/).
  → ~৳140 per $1 retail; 70% ≈ ৳100 per $1.
- UK / Japan / HK / Saudi / Swiss are SCALED from the USA anchor using approximate
  FX (GBP ~1.32× USD, JPY ~0.0064, HKD ~0.128, SAR ~0.266, CHF ~1.24) and Clova's
  lower UK rate (73% vs 78% US, https://www.clova.cc/gift-card-rates). They are
  estimates — he should adjust any number before applying.
- Denominations per product are already in the DB description field (e.g. USA
  $10/$15/$25/$50/$100; UK £10/£25/£50; Japan ¥1000/3000/5000/10000/20000;
  HK HK$200/500/1000; Saudi 20/50/100/300/400; Swiss 10/30/50/100).

## Card Buy packages — what HE charges a buyer (new products under category 3, `buy_price`)

Suggested selling prices, just under AroraShop retail (৳718 / ৳1,399 / ৳2,153 /
৳3,497 / ৳6,993 / ৳13,986 for $5–$100):

| Card | Draft buy_price (BDT) |
|---|---|
| $5 | 700 |
| $10 | 1,350 |
| $15 | 2,050 |
| $25 | 3,400 |
| $50 | 6,800 |
| $100 | 13,500 |

## Play Points Accounts (category 2) — NO draft

No market benchmark was found for loaded Play Points accounts, so no prices are
suggested here. He needs to give the account tiers (e.g. points loaded per
account) and the price per tier.

## Discount Coupon Sell (NEW 30 Nov 13:56 Dhaka — menu option added after the first draft)

6 coupon products created in the live DB (kind='coupon', Category "Discount
Coupons", ids 33–38, currency BDT, `sell_rate` NULL — verified 2026-11-30
~14:40 Dhaka). Tapping a coupon shows its price when set, otherwise
"Not configured yet" (verified live 14:01 Dhaka).

Draft buy-back prices use the SAME ~70% rule as the Sell rates above
(৳100 per $1 of face value), because a coupon is worth roughly its face value
to a buyer who can use it:

| Coupon | Product id | Draft sell_rate (BDT) |
|---|---|---|
| $1 Coupon | 33 | **70** |
| $2 Coupon | 34 | **140** |
| $3 Coupon | 35 | **210** |
| $4 Coupon | 36 | **280** |
| 95% $4 | 37 | **— needs his call** |
| 95% $10 | 38 | **— needs his call** |

⚠️ The two "95%" coupons have NO draft price: it is unclear what "95%" means
(95% off up to $4 / $10? or a $4 / $10 coupon sold at 95% of face?). If it
means a discount worth $4 / $10 at 95%, the 70% rule would give ~৳265 / ~৳665 —
but do NOT apply those numbers until he confirms what the coupons are.
He only needs to say what each 95% coupon is worth in BDT (or what it does),
and the table is complete.

## PlayPass Offers (NEW 30 Nov 15:37 Dhaka — menu option added 15:18, offers added 15:37)

2 products in the live DB (kind='playpass_offer', Category "PlayPass Offers",
ids 39–40, `sell_rate` NULL — verified 2026-11-30 ~15:40 Dhaka). Tapping
either shows "Not configured yet" (verified live 15:38 Dhaka).

| Offer | Product id | Draft sell_rate (BDT) |
|---|---|---|
| Roblox 80% $5 Offer | 39 | **— needs his call** |
| Roblox 80% $5 with $1 | 40 | **— needs his call** |

⚠️ NO draft price: it is unclear what "80%" means — same ambiguity as the
95% coupons. Suggested reading (do NOT apply until he confirms): if 80% is
the payout rate on face value, $5 → $4 ≈ **৳400** (at the ৳100/$1 anchor) and
"$5 with $1" ($6 face) → $4.80 ≈ **৳480**. He only needs to say what each
offer pays out in BDT (or what "80%" means), and the table is complete.

## How to apply (only after his approval)

1. `UPDATE product_prices SET sell_rate = <rate> WHERE product_id IN (1, 2, 18, 20, 27, 30);`
2. Create Card Buy products under category_id 3 with `product_prices.buy_price`
   per the table above (min_qty 1, max_qty 1 per package).
3. `UPDATE product_prices SET sell_rate = <rate> WHERE product_id IN (33, 34, 35, 36);`
   (coupons 37–38 and PlayPass offers 39–40 only after he confirms what the
   95% / 80% figures mean).
4. Restart the bot, then live-test Sell → USA and Buy → Card Buy.

## Verified alongside this draft (2026-11-30 ~13:42–13:44 Dhaka)

- Bot process running: PID 2589, `.venv/bin/python main.py`, started 13:42 Dhaka;
  log shows updates handled 13:43:44–13:43:52 (bot id 9271871083) — bot is live.
- Welcome text (commit 10d7619) contains both group links in EN + BN:
  Payment Proof https://t.me/+QcDsvtIQMXxjYWI1, Main & Support https://t.me/+5ImL-ulVZQFlZGFl.
- Keep-alive fix commit f8efe3c explains the 13:37 restart failure (pgrep
  self-match); bot restarted 13:42 after the fix.
- Browser windows: none open — the logo/groups browser task (52e275c7 redo as
  32107a59) has finished and closed.
