#!/usr/bin/env python3
"""One-off restore of PLAY POINT bot configuration (config ONLY, no user data).

Source of truth: ~/workspace/backups/play-point-db-2026-11-30.db (2026-11-30,
14 orders / 6 pending at backup time). The config rows below were dumped
verbatim from that backup and embedded as JSON.

Restores: categories, roles, permissions, products, product_prices,
role_permissions, system_settings, payment_methods (ONLY if the target has
0 — if it already has the 2 restored methods they are verified, not
duplicated), admins + admin_roles (super admin 8502501681 only, user id
mapped to the target DB's user row for that Telegram ID).

NEVER touches user data: users, orders, order_items, order_status_history,
wallets, wallet_ledger, transactions, deposit_requests, withdrawal_requests,
payment_submissions, support_tickets, activity_logs, cancellation_requests,
receipts, referrals, notifications, announcements, coupons, free_vpn_stock.
It only READS users (to find the super admin's id) and alembic_version
(schema guard). It never touches alembic_version itself.

Usage (run ONCE on Render against the live DB, then remove this file):
    python3 restore_config_from_backup.py [/data/play_point.db]

Safety guards (any failure aborts BEFORE any write):
  - target schema must contain all expected tables; alembic_version must be
    0005 or absent (a create_all-built DB has no alembic row — same schema)
  - target must contain a user with telegram_id 8502501681
  - target orders must be 0 (fresh DB — refuse to touch a live DB with orders)
  - target payment_methods must be 0 or 2 (anything else = unexpected state)
Exit code 0 = restored and fully verified (every table re-read and compared
row-for-row against the embedded data). Non-zero = aborted or mismatch.
"""
import json
import sqlite3
import sys

CONFIG = json.loads(r'''{"categories":{"columns":["id","name","kind","is_active","sort_order","created_at","updated_at"],"rows":[[1,"Play Credits","sell",1,1,"2026-11-30 06:53:32.162653","2026-11-30 06:53:32.162661"],[2,"👤 Play Points Accounts","buy",1,1,"2026-11-30 07:11:06.478542","2026-11-30 07:11:06.478551"],[3,"💳 Card Buy","buy",1,2,"2026-11-30 07:11:06.577483","2026-11-30 07:11:06.577490"],[4,"Discount Coupons","sell",1,2,"2026-11-30 07:57:30.868906","2026-11-30 07:57:30.868913"],[5,"PlayPass Offers","sell",1,3,"2026-11-30 09:37:15.405272","2026-11-30 09:37:15.405279"],[6,"Point Sell","sell",1,4,"2026-11-30 09:47:10.139288","2026-11-30 09:47:10.139297"],[7,"⭐ Star Sell","sell",1,5,"2026-11-30 13:47:17.919777","2026-11-30 13:47:17.919791"]]},"roles":{"columns":["id","name","description"],"rows":[[1,"super_admin","super_admin role"],[2,"admin","admin role"],[3,"order_manager","order_manager role"],[4,"finance_manager","finance_manager role"],[5,"support_manager","support_manager role"]]},"permissions":{"columns":["id","code","description"],"rows":[[1,"users.view","users.view"],[2,"users.suspend","users.suspend"],[3,"orders.view","orders.view"],[4,"orders.approve","orders.approve"],[5,"orders.reject","orders.reject"],[6,"products.manage","products.manage"],[7,"pricing.manage","pricing.manage"],[8,"finance.view","finance.view"],[9,"finance.approve","finance.approve"],[10,"finance.adjust","finance.adjust"],[11,"finance.refund","finance.refund"],[12,"payments.manage","payments.manage"],[13,"reports.view","reports.view"],[14,"reports.export","reports.export"],[15,"system.manage","system.manage"],[16,"roles.manage","roles.manage"],[17,"support.answer","support.answer"],[18,"announcements.manage","announcements.manage"]]},"products":{"columns":["id","category_id","name","description","kind","is_active","created_at","updated_at"],"rows":[[1,1,"🇺🇸 USA Play Credit","Denominations: $10, $15, $25, $50, $100 (USD)","play_credit",1,"2026-11-30 06:53:32.242959","2026-11-30 06:53:32.242965"],[2,1,"🇬🇧 UK Play Credit","Denominations: £10, £25, £50 (GBP)","play_credit",1,"2026-11-30 06:53:32.481865","2026-11-30 06:53:32.481872"],[3,1,"🇨🇦 Canada Play Credit","Denominations: $10, $15, $25, $50 (CAD)","play_credit",0,"2026-11-30 06:53:32.778969","2026-11-30 07:00:04.202500"],[4,1,"🇦🇺 Australia Play Credit","Denominations: $20, $30, $50, $100, $300, $500 (AUD)","play_credit",0,"2026-11-30 06:53:33.041205","2026-11-30 07:00:04.327637"],[5,1,"🇳🇿 New Zealand Play Credit","Denominations: $20, $30, $50 (NZD)","play_credit",0,"2026-11-30 06:53:33.307618","2026-11-30 07:00:04.422987"],[6,1,"🇮🇳 India Play Credit","Denominations: 100, 300, 500, 1000, 1500 (INR)","play_credit",0,"2026-11-30 06:53:33.561156","2026-11-30 07:00:04.623713"],[7,1,"🇩🇪 Germany Play Credit","Denominations: €5, €10, €15, €25, €50, €100 (EUR)","play_credit",0,"2026-11-30 06:53:33.805992","2026-11-30 07:00:04.716803"],[8,1,"🇫🇷 France Play Credit","Denominations: €5, €15, €25, €50, €100 (EUR)","play_credit",0,"2026-11-30 06:53:34.060882","2026-11-30 07:00:04.804813"],[9,1,"🇮🇹 Italy Play Credit","Denominations: €15, €25, €50, €100 (EUR)","play_credit",0,"2026-11-30 06:53:34.318527","2026-11-30 07:00:04.890573"],[10,1,"🇪🇸 Spain Play Credit","Denominations: €5, €15, €25, €50, €100 (EUR)","play_credit",0,"2026-11-30 06:53:34.598938","2026-11-30 07:00:04.977510"],[11,1,"🇦🇹 Austria Play Credit","Denominations: €5, €15, €25, €50, €100 (EUR)","play_credit",0,"2026-11-30 06:53:34.845136","2026-11-30 07:01:08.912261"],[12,1,"🇧🇪 Belgium Play Credit","Denominations: €5, €10, €25, €50 (EUR)","play_credit",0,"2026-11-30 06:53:35.134618","2026-11-30 07:01:09.003658"],[13,1,"🇳🇱 Netherlands Play Credit","Denominations: €15, €25, €50 (EUR)","play_credit",0,"2026-11-30 06:53:35.387523","2026-11-30 07:01:09.102878"],[14,1,"🇫🇮 Finland Play Credit","Denominations: €5 - €200 (EUR)","play_credit",0,"2026-11-30 06:53:35.636105","2026-11-30 07:01:09.222573"],[15,1,"🇬🇷 Greece Play Credit","Denominations: €15, €25, €50 (EUR)","play_credit",0,"2026-11-30 06:53:35.880966","2026-11-30 07:01:09.304187"],[16,1,"🇮🇪 Ireland Play Credit","Denominations: €15, €25, €50 (EUR)","play_credit",0,"2026-11-30 06:53:36.132827","2026-11-30 07:01:09.394577"],[17,1,"🇵🇹 Portugal Play Credit","Denominations: €15, €25, €50 (EUR)","play_credit",0,"2026-11-30 06:53:36.418850","2026-11-30 07:01:09.476162"],[18,1,"🇯🇵 Japan Play Credit","Denominations: ¥1000, ¥3000, ¥5000, ¥10000, ¥20000 (JPY)","play_credit",1,"2026-11-30 06:53:36.688174","2026-11-30 07:01:51.533537"],[19,1,"🇰🇷 South Korea Play Credit","Denominations: ₩10000, ₩15000, ₩30000, ₩50000, ₩100000 (KRW)","play_credit",0,"2026-11-30 06:53:36.943708","2026-11-30 07:00:05.183329"],[20,1,"🇭🇰 Hong Kong Play Credit","Denominations: HK$200, HK$500, HK$1000 (HKD)","play_credit",1,"2026-11-30 06:53:37.209018","2026-11-30 06:53:37.209023"],[21,1,"🇮🇩 Indonesia Play Credit","Denominations: 5000, 20000, 50000, 100000, 150000, 500000 (IDR)","play_credit",0,"2026-11-30 06:53:37.512851","2026-11-30 07:01:09.567451"],[22,1,"🇧🇷 Brazil Play Credit","Denominations: R$10, R$15, R$30, R$50, R$100 (BRL)","play_credit",0,"2026-11-30 06:53:37.756112","2026-11-30 07:00:05.549922"],[23,1,"🇲🇽 Mexico Play Credit","Denominations: $100, $200, $300, $600 (MXN)","play_credit",0,"2026-11-30 06:53:38.002808","2026-11-30 07:00:05.666761"],[24,1,"🇨🇴 Colombia Play Credit","Denominations: $10000, $30000, $50000, $100000, $250000 (COP)","play_credit",0,"2026-11-30 06:53:38.264747","2026-11-30 07:01:09.649668"],[25,1,"🇵🇱 Poland Play Credit","Denominations: 10, 20, 50, 75, 150, 400 zł (PLN)","play_credit",0,"2026-11-30 06:53:38.514769","2026-11-30 07:01:09.728813"],[26,1,"🇿🇦 South Africa Play Credit","Denominations: R10 - R5000 (ZAR)","play_credit",0,"2026-11-30 06:53:38.768699","2026-11-30 07:01:09.810873"],[27,1,"🇸🇦 Saudi Arabia Play Credit","Denominations: 20, 50, 100, 300, 400 (SAR)","play_credit",1,"2026-11-30 06:53:39.011251","2026-11-30 06:53:39.011258"],[28,1,"🇦🇪 UAE Play Credit","Denominations: 30, 50, 100, 300, 500 (AED)","play_credit",0,"2026-11-30 06:53:39.273498","2026-11-30 07:00:05.417801"],[29,1,"🇹🇷 Turkey Play Credit","Denominations: 25, 50, 100 (TRY)","play_credit",0,"2026-11-30 06:53:39.503696","2026-11-30 07:01:51.628154"],[30,1,"🇨🇭 Switzerland Play Credit","Denominations: 10, 30, 50, 100 (CHF)","play_credit",1,"2026-11-30 06:53:39.779083","2026-11-30 06:53:39.779091"],[31,1,"🇮🇶 Iraq Play Credit","Denominations: 2000, 5000, 10000, 25000, 50000, 100000, 150000 (IQD)","play_credit",0,"2026-11-30 06:53:40.006121","2026-11-30 07:01:09.889704"],[32,1,"🇻🇳 Vietnam Play Credit","Denominations: 30000, 50000, 100000, 200000, 300000, 500000, 1000000, 2000000, 3000000 (VND)","play_credit",0,"2026-11-30 06:53:40.257899","2026-11-30 07:01:09.962454"],[33,4,"$1 Coupon","Discount coupon, 1 USD face value. Price in BDT — set by admin.","coupon",1,"2026-11-30 07:57:30.979432","2026-11-30 07:57:30.979440"],[34,4,"$2 Coupon","Discount coupon, 2 USD face value. Price in BDT — set by admin.","coupon",1,"2026-11-30 07:57:31.150048","2026-11-30 07:57:31.150054"],[35,4,"$3 Coupon","Discount coupon, 3 USD face value. Price in BDT — set by admin.","coupon",1,"2026-11-30 07:57:31.310999","2026-11-30 07:57:31.311005"],[36,4,"$4 Coupon","Discount coupon, 4 USD face value. Price in BDT — set by admin.","coupon",1,"2026-11-30 07:57:31.462752","2026-11-30 07:57:31.462769"],[37,4,"95% $4","Discount coupon, 95% of 4 USD face value. Price in BDT — set by admin.","coupon",1,"2026-11-30 07:57:31.613473","2026-11-30 09:30:39.825713"],[38,4,"95% $10","Discount coupon, 95% of 10 USD face value. Price in BDT — set by admin.","coupon",1,"2026-11-30 07:57:31.775090","2026-11-30 09:30:39.825720"],[39,5,"Roblox 80% $5 Offer","PlayPass offer — price not set yet.","playpass_offer",1,"2026-11-30 09:37:15.504068","2026-11-30 09:37:15.504075"],[40,5,"Roblox 80% $5 with $1","PlayPass offer — price not set yet.","playpass_offer",1,"2026-11-30 09:37:15.598666","2026-11-30 09:37:15.598673"],[41,6,"200 Points","Sell 200 Play Points in one package.","point_sell",1,"2026-11-30 09:47:10.284133","2026-11-30 09:47:10.284140"],[42,6,"400 Points","Sell 400 Play Points in one package.","point_sell",1,"2026-11-30 09:47:10.554414","2026-11-30 09:47:10.554422"],[43,6,"600 Points","Sell 600 Play Points in one package.","point_sell",1,"2026-11-30 09:47:10.904987","2026-11-30 09:47:10.904994"],[44,6,"800 Points","Sell 800 Play Points in one package.","point_sell",1,"2026-11-30 09:47:11.142783","2026-11-30 09:47:11.142790"],[45,6,"1000 Points","Sell 1000 Play Points in one package.","point_sell",1,"2026-11-30 09:47:11.507673","2026-11-30 09:47:11.507681"],[46,6,"1200 Points","Sell 1200 Play Points in one package.","point_sell",1,"2026-11-30 09:47:11.682703","2026-11-30 09:47:11.682709"],[47,6,"1400 Points","Sell 1400 Play Points in one package.","point_sell",1,"2026-11-30 09:47:11.841999","2026-11-30 09:47:11.842006"],[48,6,"1600 Points","Sell 1600 Play Points in one package.","point_sell",1,"2026-11-30 09:47:12.063917","2026-11-30 09:47:12.063924"],[49,6,"1800 Points","Sell 1800 Play Points in one package.","point_sell",1,"2026-11-30 09:47:12.262410","2026-11-30 09:47:12.262417"],[50,6,"2000 Points","Sell 2000 Play Points in one package.","point_sell",1,"2026-11-30 09:47:12.427284","2026-11-30 09:47:12.427291"],[52,6,"5000 Points","Sell 5000 Play Points in one package.","point_sell",1,"2026-11-30 10:05:23.622620","2026-11-30 10:05:23.622623"],[53,6,"✏️ Custom Amount","Sell any custom amount of Play Points.","point_sell",1,"2026-11-30 10:09:47.759533","2026-11-30 10:09:47.759542"],[54,7,"150 Stars","Sell 150 Telegram Stars in one package.","star",1,"2026-11-30 13:47:18.023022","2026-11-30 13:47:18.023029"],[55,7,"250 Stars","Sell 250 Telegram Stars in one package.","star",1,"2026-11-30 13:47:18.340595","2026-11-30 13:47:18.340602"],[56,7,"350 Stars","Sell 350 Telegram Stars in one package.","star",1,"2026-11-30 13:47:18.658522","2026-11-30 13:47:18.658529"],[57,7,"500 Stars","Sell 500 Telegram Stars in one package.","star",1,"2026-11-30 13:47:18.880080","2026-11-30 13:47:18.880086"],[58,7,"750 Stars","Sell 750 Telegram Stars in one package.","star",1,"2026-11-30 13:47:19.107878","2026-11-30 13:47:19.107884"],[59,7,"1000 Stars","Sell 1000 Telegram Stars in one package.","star",1,"2026-11-30 13:47:19.372865","2026-11-30 13:47:19.372871"],[60,7,"✏️ Custom Amount","Sell any custom amount of Telegram Stars.","star",1,"2026-11-30 13:51:46.476862","2026-11-30 13:51:46.476869"],[61,2,"🇺🇸 USA Play Points Account","Play Points account. Your own email is required.","buy",1,"2026-11-30 14:13:08.379154","2026-11-30 14:13:08.379163"],[62,2,"🇬🇧 UK Play Points Account","Play Points account. Your own email is required.","buy",1,"2026-11-30 14:13:08.572873","2026-11-30 14:13:08.572879"],[63,2,"🇯🇵 Japan Play Points Account","Play Points account. Your own email is required.","buy",1,"2026-11-30 14:13:08.763808","2026-11-30 14:13:08.763813"],[64,2,"🇭🇰 Hong Kong Play Points Account","Play Points account. Your own email is required.","buy",1,"2026-11-30 14:13:08.949148","2026-11-30 14:13:08.949154"],[65,2,"🇸🇦 Saudi Arabia Play Points Account","Play Points account. Your own email is required.","buy",1,"2026-11-30 14:13:09.228859","2026-11-30 14:13:09.228865"],[66,2,"🇨🇭 Switzerland Play Points Account","Play Points account. Your own email is required.","buy",1,"2026-11-30 14:13:09.462550","2026-11-30 14:13:09.462557"]]},"product_prices":{"columns":["id","product_id","min_qty","max_qty","buy_price","sell_rate","currency","is_active","created_at","updated_at"],"rows":[[1,1,1,1000,null,60,"USD",1,"2026-11-30 06:53:32.324125","2026-11-30 10:05:23.574720"],[2,2,1,1000,null,55,"GBP",1,"2026-11-30 06:53:32.604114","2026-11-30 10:05:23.586456"],[3,3,1,1000,null,null,"CAD",1,"2026-11-30 06:53:32.872932","2026-11-30 06:53:32.954077"],[4,4,1,1000,null,null,"AUD",1,"2026-11-30 06:53:33.127272","2026-11-30 06:53:33.214891"],[5,5,1,1000,null,null,"NZD",1,"2026-11-30 06:53:33.402618","2026-11-30 06:53:33.477288"],[6,6,1,1000,null,null,"INR",1,"2026-11-30 06:53:33.647466","2026-11-30 06:53:33.726577"],[7,7,1,1000,null,null,"EUR",1,"2026-11-30 06:53:33.886860","2026-11-30 06:53:33.963741"],[8,8,1,1000,null,null,"EUR",1,"2026-11-30 06:53:34.142714","2026-11-30 06:53:34.221999"],[9,9,1,1000,null,null,"EUR",1,"2026-11-30 06:53:34.410764","2026-11-30 06:53:34.513266"],[10,10,1,1000,null,null,"EUR",1,"2026-11-30 06:53:34.685348","2026-11-30 06:53:34.765738"],[11,11,1,1000,null,null,"EUR",1,"2026-11-30 06:53:34.979097","2026-11-30 06:53:35.059079"],[12,12,1,1000,null,null,"EUR",1,"2026-11-30 06:53:35.228428","2026-11-30 06:53:35.310382"],[13,13,1,1000,null,null,"EUR",1,"2026-11-30 06:53:35.467250","2026-11-30 06:53:35.554258"],[14,14,1,1000,null,null,"EUR",1,"2026-11-30 06:53:35.719168","2026-11-30 06:53:35.799073"],[15,15,1,1000,null,null,"EUR",1,"2026-11-30 06:53:35.961370","2026-11-30 06:53:36.054329"],[16,16,1,1000,null,null,"EUR",1,"2026-11-30 06:53:36.216159","2026-11-30 06:53:36.294402"],[17,17,1,1000,null,null,"EUR",1,"2026-11-30 06:53:36.513817","2026-11-30 06:53:36.605776"],[18,18,1,1000,null,null,"JPY",1,"2026-11-30 06:53:36.780659","2026-11-30 06:53:36.859356"],[19,19,1,1000,null,null,"KRW",1,"2026-11-30 06:53:37.033915","2026-11-30 06:53:37.124802"],[20,20,1,1000,null,null,"HKD",1,"2026-11-30 06:53:37.298755","2026-11-30 06:53:37.433069"],[21,21,1,1000,null,null,"IDR",1,"2026-11-30 06:53:37.594198","2026-11-30 06:53:37.671491"],[22,22,1,1000,null,null,"BRL",1,"2026-11-30 06:53:37.840501","2026-11-30 06:53:37.919331"],[23,23,1,1000,null,null,"MXN",1,"2026-11-30 06:53:38.096668","2026-11-30 06:53:38.181771"],[24,24,1,1000,null,null,"COP",1,"2026-11-30 06:53:38.353945","2026-11-30 06:53:38.434409"],[25,25,1,1000,null,null,"PLN",1,"2026-11-30 06:53:38.601717","2026-11-30 06:53:38.688579"],[26,26,1,1000,null,null,"ZAR",1,"2026-11-30 06:53:38.844579","2026-11-30 06:53:38.931404"],[27,27,1,1000,null,null,"SAR",1,"2026-11-30 06:53:39.112561","2026-11-30 06:53:39.194715"],[28,28,1,1000,null,null,"AED",1,"2026-11-30 06:53:39.351036","2026-11-30 06:53:39.428303"],[29,29,1,1000,null,null,"TRY",1,"2026-11-30 06:53:39.581573","2026-11-30 06:53:39.704790"],[30,30,1,1000,null,70,"CHF",1,"2026-11-30 06:53:39.859302","2026-11-30 10:05:23.596970"],[31,31,1,1000,null,null,"IQD",1,"2026-11-30 06:53:40.084945","2026-11-30 06:53:40.182657"],[32,32,1,1000,null,null,"VND",1,"2026-11-30 06:53:40.335798","2026-11-30 06:53:40.407952"],[33,33,1,1,null,45,"BDT",1,"2026-11-30 07:57:31.067677","2026-11-30 10:05:23.598979"],[34,34,1,1,null,90,"BDT",1,"2026-11-30 07:57:31.232954","2026-11-30 10:05:23.600888"],[35,35,1,1,null,135,"BDT",1,"2026-11-30 07:57:31.387442","2026-11-30 10:05:23.602556"],[36,36,1,1,null,180,"BDT",1,"2026-11-30 07:57:31.537518","2026-11-30 10:05:23.604094"],[37,37,1,1,null,195,"BDT",1,"2026-11-30 07:57:31.692988","2026-11-30 10:05:23.605673"],[38,38,1,1,null,450,"BDT",1,"2026-11-30 07:57:31.852043","2026-11-30 10:05:23.607143"],[39,41,200,200,null,200,"BDT",1,"2026-11-30 09:47:10.437162","2026-11-30 10:05:23.608629"],[40,42,400,400,null,420,"BDT",1,"2026-11-30 09:47:10.760616","2026-11-30 10:05:23.610093"],[41,43,600,600,null,850,"BDT",1,"2026-11-30 09:47:11.014203","2026-11-30 10:05:23.611557"],[42,44,800,800,null,1050,"BDT",1,"2026-11-30 09:47:11.259275","2026-11-30 10:05:23.613032"],[43,45,1000,1000,null,1250,"BDT",1,"2026-11-30 09:47:11.605620","2026-11-30 10:05:23.614519"],[44,46,1200,1200,null,1750,"BDT",1,"2026-11-30 09:47:11.763052","2026-11-30 10:05:23.616004"],[45,47,1400,1400,null,1950,"BDT",1,"2026-11-30 09:47:11.936128","2026-11-30 10:05:23.617404"],[46,48,1600,1600,null,2200,"BDT",1,"2026-11-30 09:47:12.153317","2026-11-30 10:05:23.618799"],[47,49,1800,1800,null,2700,"BDT",1,"2026-11-30 09:47:12.341095","2026-11-30 10:05:23.620154"],[48,50,2000,2000,null,3000,"BDT",1,"2026-11-30 09:47:12.520234","2026-11-30 10:05:23.623281"],[50,52,5000,5000,null,8000,"BDT",1,"2026-11-30 10:05:23.707797","2026-11-30 10:05:23.707803"],[51,39,1,1,null,60,"BDT",1,"2026-11-30 10:05:23.808529","2026-11-30 10:05:23.808536"],[52,40,1,1,null,200,"BDT",1,"2026-11-30 10:05:23.891622","2026-11-30 10:05:23.891629"],[53,53,1,100000,null,null,"BDT",1,"2026-11-30 10:09:47.837408","2026-11-30 10:09:47.837417"],[54,54,150,150,null,165,"BDT",1,"2026-11-30 13:47:18.194357","2026-11-30 13:47:18.194363"],[55,55,250,250,null,275,"BDT",1,"2026-11-30 13:47:18.531175","2026-11-30 13:47:18.531182"],[56,56,350,350,null,385,"BDT",1,"2026-11-30 13:47:18.763340","2026-11-30 13:47:18.763345"],[57,57,500,500,null,550,"BDT",1,"2026-11-30 13:47:18.982307","2026-11-30 13:47:18.982313"],[58,58,750,750,null,825,"BDT",1,"2026-11-30 13:47:19.216456","2026-11-30 13:47:19.216462"],[59,59,1000,1000,null,1100,"BDT",1,"2026-11-30 13:47:19.525270","2026-11-30 13:47:19.525277"],[60,60,1,100000,null,null,"BDT",1,"2026-11-30 13:51:46.590801","2026-11-30 13:51:46.590807"],[61,61,1,10,20,null,"BDT",1,"2026-11-30 14:13:08.470171","2026-11-30 14:13:08.470179"],[62,62,1,10,20,null,"BDT",1,"2026-11-30 14:13:08.668091","2026-11-30 14:13:08.668098"],[63,63,1,10,20,null,"BDT",1,"2026-11-30 14:13:08.860231","2026-11-30 14:13:08.860237"],[64,64,1,10,20,null,"BDT",1,"2026-11-30 14:13:09.119951","2026-11-30 14:13:09.119958"],[65,65,1,10,20,null,"BDT",1,"2026-11-30 14:13:09.338631","2026-11-30 14:13:09.338637"],[66,66,1,10,20,null,"BDT",1,"2026-11-30 14:13:09.559701","2026-11-30 14:13:09.559707"]]},"role_permissions":{"columns":["role_id","permission_id"],"rows":[[1,1],[1,2],[1,3],[1,4],[1,5],[1,6],[1,7],[1,8],[1,9],[1,10],[1,11],[1,12],[1,13],[1,14],[1,15],[1,16],[1,17],[1,18],[2,1],[2,2],[2,3],[2,4],[2,5],[2,6],[2,7],[2,8],[2,9],[2,10],[2,11],[2,12],[2,13],[2,14],[2,15],[2,17],[2,18],[3,3],[3,4],[3,5],[3,1],[3,17],[4,8],[4,9],[4,10],[4,11],[4,3],[4,13],[5,1],[5,17],[5,3],[5,18]]},"system_settings":{"columns":["id","key","value","description","updated_at"],"rows":[[1,"maintenance_mode","false","When true, non-admin users see a maintenance message.","2026-11-30 06:23:54.838446"]]},"payment_methods":{"columns":["id","name","account_name","account_number","instructions","is_active","sort_order","created_at","updated_at"],"rows":[[1,"bKash","Nayeem Ahamed Abir","01326630510","Send Money to this number, then send the TrxID here. / এই নম্বরে Send Money করুন, তারপর TrxID পাঠান।",1,1,"2026-11-30 06:37:52.921528","2026-11-30 06:37:53.005577"],[2,"Nagad","Nayeem Ahamed Abir","01326630510","Send Money to this number, then send the TrxID here. / এই নম্বরে Send Money করুন, তারপর TrxID পাঠান।",1,2,"2026-11-30 06:37:53.006477","2026-11-30 06:37:53.085423"]]},"admins":{"columns":["id","user_id","added_by","created_at","updated_at"],"rows":[[1,1,8502501681,"2026-11-30 06:23:55.030819","2026-11-30 06:23:55.030823"]]},"admin_roles":{"columns":["admin_id","role_id"],"rows":[[1,1]]}}''')

DB_PATH = sys.argv[1] if len(sys.argv) > 1 else "/data/play_point.db"
ADMIN_TELEGRAM_ID = 8502501681
EXPECTED_VERSION = "0005"

# Tables the script may write (config only). Everything else is read-only.
WRITE_TABLES = [
    "categories",
    "roles",
    "permissions",
    "products",
    "product_prices",
    "role_permissions",
    "system_settings",
    "payment_methods",
    "admins",
    "admin_roles",
]
# Tables shown in the pre/post count report (read-only for the user-data ones).
REPORT_TABLES = WRITE_TABLES + [
    "users", "orders", "wallets", "wallet_ledger", "transactions",
    "deposit_requests", "withdrawal_requests", "support_tickets",
    "activity_logs", "order_items", "order_status_history",
    "payment_submissions", "cancellation_requests", "announcements",
    "coupons", "free_vpn_stock", "notifications", "receipts", "referrals",
]


def counts(conn):
    out = {}
    for t in REPORT_TABLES:
        try:
            out[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        except sqlite3.Error as e:
            out[t] = f"ERR {e}"
    return out


def fetch_rows(conn, table):
    cols = CONFIG[table]["columns"]
    order = "ORDER BY id" if "id" in cols else ""
    return [list(r) for r in conn.execute(f"SELECT * FROM {table} {order}")]


def main():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA busy_timeout = 30000")
    print(f"DB: {DB_PATH}")
    pre = counts(conn)
    print("PRE counts:", json.dumps(pre, ensure_ascii=False))

    # ---- guards (before any write) ----
    # Schema guard: the backup carries alembic 0005, but a DB built by
    # init_db()/create_all (like Render's fresh DB) has no alembic_version
    # row at all — both come from the same models.py, so accept either.
    # The stronger check below is the table list itself.
    try:
        ver = conn.execute("SELECT version_num FROM alembic_version").fetchone()
        ver = ver[0] if ver else None
    except sqlite3.Error:
        ver = None
    if ver not in ("0005", None):
        print(f"ABORT: alembic_version={ver!r}, expected '0005' or missing")
        return 2
    print(f"alembic_version: {ver!r} (accepted)")
    have_tables = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    missing_tables = sorted(set(REPORT_TABLES) - have_tables)
    if missing_tables:
        print(f"ABORT: target DB is missing tables: {missing_tables}")
        return 2
    row = conn.execute(
        "SELECT id FROM users WHERE telegram_id = ?", (ADMIN_TELEGRAM_ID,)
    ).fetchone()
    if row is None:
        print(f"ABORT: no user with telegram_id={ADMIN_TELEGRAM_ID} in target DB")
        return 2
    target_admin_user_id = row[0]
    print(f"Target super-admin user id: {target_admin_user_id}")
    if pre.get("orders", 0) != 0:
        print(f"ABORT: target has {pre['orders']} orders — not a fresh DB, refusing")
        return 2
    pm_count = pre.get("payment_methods", -1)
    if pm_count not in (0, 2):
        print(f"ABORT: payment_methods={pm_count}, expected 0 or 2")
        return 2
    if pm_count == 2:
        names = [r[0] for r in conn.execute(
            "SELECT name FROM payment_methods ORDER BY id")]
        if names != ["bKash", "Nagad"]:
            print(f"ABORT: existing payment_methods are {names}, expected [bKash, Nagad]")
            return 2
        print("payment_methods already present (bKash + Nagad) — will verify, not duplicate")

    # ---- restore (single transaction) ----
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.isolation_level = None
    conn.execute("BEGIN IMMEDIATE")
    try:
        for table in WRITE_TABLES:
            if table == "payment_methods" and pm_count == 2:
                continue  # already restored via dashboard; verify later
            cols = CONFIG[table]["columns"]
            rows = CONFIG[table]["rows"]
            if table == "admins":
                # Map the backup's user_id (1) to the target's super-admin id.
                idx = cols.index("user_id")
                rows = [list(r) for r in rows]
                for r in rows:
                    r[idx] = target_admin_user_id
            placeholders = ",".join("?" * len(cols))
            collist = ",".join(f'"{c}"' for c in cols)
            conn.execute(f"DELETE FROM {table}")
            conn.executemany(
                f"INSERT INTO {table} ({collist}) VALUES ({placeholders})", rows
            )
            print(f"restored {table}: {len(rows)} rows")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")

    # ---- verify ----
    problems = conn.execute("PRAGMA foreign_key_check").fetchall()
    if problems:
        print(f"ABORT: foreign_key_check violations: {problems}")
        return 3
    post = counts(conn)
    print("POST counts:", json.dumps(post, ensure_ascii=False))
    ok = True
    for table in WRITE_TABLES:
        expected = CONFIG[table]["rows"]
        if table == "admins":
            idx = CONFIG[table]["columns"].index("user_id")
            expected = [list(r) for r in expected]
            for r in expected:
                r[idx] = target_admin_user_id
        actual = fetch_rows(conn, table)
        if table == "payment_methods" and pm_count == 2:
            # Skipped (already restored via the dashboard): dashboard rows
            # carry different timestamps, so compare business values only.
            biz = ["name", "account_name", "account_number", "instructions", "is_active"]
            idxs = [CONFIG[table]["columns"].index(c) for c in biz]
            exp_biz = sorted(tuple(r[i] for i in idxs) for r in expected)
            act_biz = sorted(tuple(r[i] for i in idxs) for r in actual)
            if act_biz != exp_biz:
                print(f"MISMATCH {table} (business values): expected {exp_biz}, got {act_biz}")
                ok = False
            else:
                print(f"VERIFIED {table}: {len(actual)} rows match backup (business values; dashboard timestamps kept)")
            continue
        # Compare as value sets (order-insensitive, exact values).
        if sorted(map(repr, actual)) != sorted(map(repr, expected)):
            print(f"MISMATCH {table}: expected {len(expected)} rows, got {len(actual)}")
            ok = False
        else:
            print(f"VERIFIED {table}: {len(actual)} rows match backup exactly")
    # Spot checks the operator asked for.
    pm = conn.execute("SELECT COUNT(*) FROM payment_methods").fetchone()[0]
    print(f"payment_methods total: {pm} (expected 2)")
    if pm != 2:
        ok = False
    if not ok:
        print("RESULT: MISMATCH — restore did not fully match the backup")
        return 3
    print("RESULT: OK — all config tables match the backup exactly; user data untouched")
    return 0


if __name__ == "__main__":
    sys.exit(main())
