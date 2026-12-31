# Lead scoring — the suggested score from the website analysis (Phase 11b.2)

The website analysis (`app/core/lead_analysis.py`) reads the lead's public site and records **measured facts** as *verified* findings, each with the page it was measured on. From those facts it **suggests** a score with the fixed rules below. A person accepts it (Lead page → Score and priority → *Fill from the website analysis*), changes it, or ignores it. The score is always the sum of its reasons.

The points say how good a fit the lead is **for PrimeBitWeb's services** (WordPress / WooCommerce, speed, mobile, SEO, care plans), not how good their website is: a weak site is a bigger opportunity.

| Reason | Points | When (all measured) |
|---|---|---|
| WooCommerce store | 25 | WooCommerce files or generator tag on the pages read |
| WordPress site | 20 | WordPress without WooCommerce |
| Other platform (move opportunity) | 10 | Shopify, Salla, Zid, Wix or Squarespace, no WordPress |
| Not set up for phones | 15 | No `meta viewport` on the home page |
| HTTPS missing | 10 | The site is not on HTTPS, or `http://` does not redirect to `https://` |
| Slow site | 10 | Home page answered in over 2000 ms, or its HTML is over 500 KB, or 5+ render-blocking scripts |
| SEO basics missing | 10 | 2 or more of: title, meta description, exactly one H1, canonical, Open Graph |
| Site looks unmaintained | 10 | The footer's latest © year is 2 or more years old |
| Reachable through public channels | 10 | Email, phone, WhatsApp or social links on the site |

Maximum 90 (capped at 100). A site that does not open gets no suggestion, only the finding that it did not open.

Not in the score: anything not measured (budget, decision maker, timing). Those come from Omar's research as *AI assessment* findings, or from the person, with their own basis.

Limits of the reading: a few pages (home + up to 2 shop/about/contact pages), robots.txt respected, 10 seconds and 1.5 MB per page, public addresses only, once per lead every 10 minutes after a successful reading (right away again when the site did not open or its address was changed), and never for a website on the do-not-contact list.


# Lead campaigns — the score of a lead found in public data (Phase 13.1)

Leads added by a campaign get a score from Overture Maps' data. The reasons, all *verified* from that data:

| Reason | Points | Goal |
|---|---|---|
| No website of its own | 40 | no website |
| No website, social page only | 35 | no website |
| Has a website to check and improve | 10 | improve website (replaced by the website analysis when the site opens) |
| Possible partner company | 30 | partners |
| Has its own website (established) | 15 | partners |
| Phone listed | 15 | all |
| Email listed | 10 | all |
| Social media page | 10 (5 for improve website) | all |
| Business in a target industry | 10 | no website, improve website |

Priority:
- **high** at 60 or more;
- **normal** at 40 or more;
- **low** below that.

For "improve website" campaigns, when the site can be read, the score becomes the analysis' reasons (table above) plus the phone, email and industry reasons.
