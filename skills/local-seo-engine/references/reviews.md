# Reviews: the ask, the reply, the rules

Reviews are a top map pack signal, and recent reviews count for more than an
old pile of them. A steady pace beats a burst; a sudden flood looks like
manipulation.

## The rules that cannot bend

From Google's contributed content policy and the FTC rule on consumer reviews
and testimonials (in force since October 2024):

- **No incentive, ever.** No payment, discount, gift card, raffle or favor for
  a review, a better review, or removing one. The FTC tolerates some neutral
  incentives; Google forbids all of them. So: none.
- **No gating.** The same request goes to every seller. No "were you happy?"
  screen before the link, and no sending the link only to the happy ones.
- **No pressure and no scripts.** Do not ask for stars, keywords, a staff
  member's name or a mention of the house or the town. Do not set staff review
  quotas.
- **No insiders.** No reviews from employees, family, contractors or partners.
- **No fakes.** Never write, buy or swap reviews, and never draft one for a
  seller to paste. AI-written reviews are fake reviews.

## The ask

- **Who:** every seller who closed, every time.
- **When:** after the sale funds (that evening or the next morning), with one
  reminder five to seven days later. Never at the closing table on a tablet.
- **How:** a text or email from the person who worked with the seller, with
  the review link and a line saying a sentence is plenty. Texting needs the
  seller's written permission, collected at contract or closing; a number in
  the CRM is not consent.
- **Spread:** most sellers use Google, but some read Facebook, Apple Maps or the
  BBB. Send some sellers there.

`local_seo.py reviews --request-text` prints compliant request texts filled
with your sender name and review link. `--check-request` holds your own draft
to the rules.

## The reply

- Reply within two business days. Owner replies help people choose you.
- Short, warm and plain, signed by a real person, the reviewer's first name
  only.
- **Never confirm anything private.** Not the price, the street, a death, a
  divorce, a foreclosure, a debt or why they sold, even when the reviewer says
  it first. "Thank you for trusting us with the house" is fine; anything that
  tells the town what the family went through is not.
- For an unhappy review: thank them, acknowledge without arguing, say what you
  will do, and invite a direct call. Do not put a phone number in the reply;
  the profile shows it.
- Google screens owner replies before they show; a reply that breaks policy is
  rejected.

`local_seo.py reviews --file reviews.csv` drafts a safe reply for each
unreplied review from a template (no model), and `--check-reply` checks your
own draft against the review rules and the seller copy rules.

## Negative, fake and extortion reviews

- A real negative review gets a calm reply drafted within a business day and
  approved by the owner. Never offer anything for removal.
- A review that breaks Google's policy (spam, a conflict of interest,
  off-topic) can be reported through the reviews management tool. Do not
  report a review only because you disagree with it.
- Someone demanding money to remove a review: use Google's extortion form with
  screenshots, and never pay.
- Never threaten a reviewer or accuse them falsely: that is review suppression
  under the FTC rule.

## Testimonials on your own pages

A testimonial on your site is your advertising. First name and town only, real
and consented in writing, no price and no hardship details, and a number or a
timeline only when it is typical.
