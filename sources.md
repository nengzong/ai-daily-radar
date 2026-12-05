# AI Daily Radar — 全球科技 × AI × 宝藏工具 × 限免羊毛 信息源清单

> `scripts/generate_radar.py` 每天并发扫描以下经实测可用的公开 RSS / API / SSR 信源，自动执行 **时效过滤** 与 **近 7 天历史日报跨天去重**，按板块均衡采样后交由 Gemini 结构化精选。
> **不局限任何垂直行业**：全球与中文最新科技/AI 热闻、剪视频/修图/效率宝藏工具、iOS/macOS/Win 正版限免与内购免费羊毛、GitHub 开源神器统统覆盖。

## A. 全球科技 & AI 一线源（8 个）

1. OpenAI News (RSS): https://openai.com/news/rss.xml
2. Google DeepMind Blog (RSS): https://deepmind.google/blog/rss.xml
3. Hugging Face Blog (RSS): https://huggingface.co/blog/feed.xml
4. TechCrunch AI (RSS): https://techcrunch.com/category/artificial-intelligence/feed/
5. The Verge AI (RSS): https://www.theverge.com/rss/ai-artificial-intelligence/index.xml
6. The Decoder (RSS): https://the-decoder.com/feed/
7. MIT Technology Review AI (RSS): https://www.technologyreview.com/topic/artificial-intelligence/feed
8. QMReader 顶级通讯聚合 (API): https://rss.qiaomu.ai/api/entries（覆盖 Product Hunt、Simon Willison、Latent Space、Ethan Mollick、TLDR AI、Ben's Bites、Superhuman AI 等；挂了回退 Simon Willison 原站 Atom）

## B. 中文一线科技 & AI 快讯（7 个）

9. 量子位 (RSS): https://www.qbitai.com/feed
10. 爱范儿 ifanr (RSS): https://www.ifanr.com/feed
11. IT之家 (RSS): https://www.ithome.com/rss/
12. 蓝点网 (RSS): https://www.landiannews.com/feed
13. 极客公园 (RSS): https://www.geekpark.net/rss
14. 宝玉的分享 (RSS): https://baoyu.io/feed.xml
15. SoPilot X/Twitter AI 热帖 (RSS): https://sopilot.net/rss/hottweets（强制提取真实 `x.com` 原推链接，过滤币圈/股市/房产噪音）

## C. 宝藏工具、创作软件 & 新鲜产品（6 个）

16. 小众软件 Appinn (RSS): https://www.appinn.com/feed/
17. 异次元软件世界 iPlaySoft (RSS): https://www.iplaysoft.com/feed
18. 少数派 sspai (RSS): https://sspai.com/feed
19. Product Hunt (Atom): https://www.producthunt.com/feed
20. AlternativeTo News (RSS): https://alternativeto.net/news/feed/
21. V2EX 分享创造 (API): https://www.v2ex.com/api/topics/show.json?node_name=create

## D. 今日限免 & 内购免费 & 软件福利（4 个）

22. GoFans 果粉限免 (SSR): https://gofans.cn/（每日 iOS / macOS App Store 正版软件限免，自动提取平台与原价）
23. SharewareOnSale (RSS): https://sharewareonsale.com/feed（筛选 100% 限免正版软件）
24. GiveawayOfTheDay (RSS): https://www.giveawayoftheday.com/feed/（每日正版软件限免）
25. V2EX 优惠/限免 (API): https://www.v2ex.com/api/topics/show.json?node_name=deals

## E. 开源神器 & 极客热榜（3 个）

26. GitHub Trending Daily: https://github.com/trending?since=daily
27. Hacker News Top Stories (API): https://hacker-news.firebaseio.com/v0/topstories.json
28. Hugging Face Daily Papers (API): https://huggingface.co/api/daily_papers

## F. 辅助监测（2 个）

29. DEX 周刊 (Atom + 正文): https://quaily.com/dingyi/feed/atom（周更，有新刊且未取材时作为 `🎨 设计与体验` 加餐）
30. App Store 5 区榜单: 静默更新 `reports/appstore-snapshot.json`，仅提取 AI 应用榜单异动，屏蔽日常/娱乐噪音
