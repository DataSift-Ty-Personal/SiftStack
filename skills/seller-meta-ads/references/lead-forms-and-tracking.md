# Lead forms and sending results back to Meta

## Instant form or your own page

| | Instant form | Your own landing page |
|---|---|---|
| Cost and quality | Cheaper leads that need qualifying questions and phone verification | Pricier leads with higher intent |
| Optimization | Meta's own lead id; built for its lead goal | Pixel plus the Conversions API, and call tracking |
| Longevity | Fine to start | Advertisers sending people to their own page tend to keep those ads running far longer |

Start with whichever is ready. The plan builds for your own page when
`business.site` is set and carries the instant form for when it is not.

## The instant form

- Use the higher intent type (it adds a review step before submitting) and turn
  on SMS phone verification.
- The property address first, as its own question.
- Two or three qualifying questions with buttons: the shape the house is in,
  when they would like to sell, who lives there, and whether they own it or are
  handling it for family. A conditional answer (for example "not in our area")
  can end on a polite close page without collecting details.
- Then name, phone and email, prefilled.
- The consent words beside the phone field, as an optional checkbox: who may
  call and text (your business by name), that it may be automated, that consent
  is not a condition of any sale, message and data rates, how to opt out.
  Counsel reviews the wording.
- A privacy policy link (required).
- A thank-you that says exactly what happens next: who calls, how soon, what
  they will ask.
- Never ask about the mortgage, payments, income, age or marital status.

`meta_ads.py form` prints this form filled with your business name.

## Sending CRM stages back to Meta

Meta finds more of what you tell it worked. Telling it only "a form was
submitted" trains it to find form fillers; telling it which leads became
qualified sellers, appointments and contracts trains it to find sellers.

- Send every stage, including the first lead, through the Conversions API for
  CRM: the stage name as the event, the time it happened (Meta rejects events
  older than 7 days or timed before the lead), the source as your CRM, and the
  lead id Meta gave the form submission (its strongest match key), plus hashed
  email and phone.
- Meta's goal that optimizes to a CRM stage needs instant forms, about 200
  leads a month, daily uploads, and a stage that 1% to 40% of leads reach
  within 28 days. A small budget rarely qualifies at first, so send the stages
  from day one and switch goals when Ads Manager offers it.
- Only qualified results should reach Meta as conversions: a junk lead sent as
  a conversion teaches it to find more junk.

## Follow-up

The ad is the start. First call within five minutes during business hours,
then several attempts over the next days, and stop any automation on a reply or
a status change. Text only with the consent the form recorded. The sibling
skill `inbound-attribution` reads a lead form payload and tells you whether you
may text it.
