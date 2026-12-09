# Seller avatars

The seven kinds of seller the inbound team builds its ads, pages and calls around, each named by the house and what the owner is doing with it, never by their money, health, age, marriage or a death. The engine is `src/inbound/avatars.py`; this page is written from it (`seller_avatars.reference_page()`), with "your county" where the copy names the place. In Slack: "Penn, show the seller avatars" (`seller_avatars`).

## The usual eleven, merged to seven

Ads may never name a death, a divorce, money trouble or age, so the seller types that differ only in that word run as one avatar. Anything about a death (a probate, an estate, "that was my mom's, she passed away") is the inherited avatar, and a lead who writes it is opened as an inherited house whatever ad it came from.

| Usual seller type | Avatar |
|---|---|
| Inherited, probate or a death in the family | Inherited house (`inherited`) |
| Tired landlord | Rental with tenants (`landlord`) |
| Major repairs | Needs work (`repairs`) |
| Code violations | Needs work (`repairs`) |
| Relocation | Moving on (`moving`) |
| Downsizing | Moving on (`moving`) |
| Vacant or out of town | Empty house (`vacant`) |
| Divorce | Co-owned house (`coowned`) |
| Pre-foreclosure | A date to sell by (`deadline`) |
| Tax delinquent | A date to sell by (`deadline`) |
| Expired listing or FSBO | left out on purpose |

Expired listings and houses for sale by their owner are left out on purpose: an expired listing or a house for sale by its owner is not worth the time, so there is no ad group or setup for it and its searches are negative keywords.

## Launch order

By default: Inherited house, Needs work, Rental with tenants, Empty house, Moving on, Co-owned house, A date to sell by. Once `seller_seed` has read who sold to investors in the county, the avatars are ranked by their share of those sales instead.

## How one avatar runs

- **Google:** its own ad group, whose final URL carries `?a=<id>` so the page says what the ad said; its exact seeds go in exact match only. The inherited, co-owned and date groups sit in a second campaign that takes no audience lists, because Google treats searches about a death, a divorce or debt as sensitive.
- **Meta:** one micro setup (one ad set at $50 a day, one ad), its callout as the first line and in the first five seconds of the video, the base angle after it, and one visual changed. A callout a person reads first never runs unread.
- **The page:** the avatar's variant of the landing page, opening with what its ads say first.
- **The call:** the lead manager's opener and questions, about the house and the plan, never a circumstance the seller did not raise.

## Inherited house (inherited)

Covers: Inherited, probate or a death in the family. A house that came to the seller through family, often after a parent or a spouse passed away and with an estate to settle.

- Who: The heir, the executor, a surviving spouse, or the family member handling the house for everyone else.
- Wants: To be done with the house without cleaning it out, fixing it up or running showings from far away.
- Worries about: Getting the family to agree, the court timeline, the cost of keeping the house, and being taken advantage of.

### Meta (one micro setup)

Callout, the first line and the first five seconds: Selling a family house nobody plans to live in?
The one visual to film: a room still full of old furniture.

A stronger callout a person must approve first: Selling an inherited house in your county?

- Primary text: Selling a family house nobody plans to live in? We buy houses in your county as they are, so nothing needs to be cleaned out, fixed or shown first. Take what you want, leave the rest, and pick the closing date. If your house is already listed with an agent, this is not for you.
- Primary text: Is the house still full of furniture? We buy houses in your county as they are: leave what you don't want, skip the repairs and showings, and choose the closing date.
- Headlines: Sell the house as it is; No clean-out needed
- Description: Leave behind what you don't want

### Google search

Ad group situation_inherited, final URL with ?a=inherited, in the campaign that takes no audience lists (bereavement).

- Phrase and exact: sell inherited house, sell inherited property, sell house in probate, sell estate house, sell house after death, sell deceased parents house
- Exact only: how to sell an inherited house, selling a house in probate, sell parents house, selling a house after a death in the family, how to sell a house after a parent dies, selling a house after a spouse dies, executor selling house

### The page (?a=inherited)

Headline: Sell an inherited house in your county as-is, on your timeline
Under it: Leave the furniture, skip the repairs and showings, and pick a closing date that works for the family.

- Take what you want and leave the rest behind
- We can work with your attorney and the probate timeline
- One offer the whole family can look over together

**Can the house be sold while probate is still open?** Often it can, with the executor's or the court's approval. We can work with your attorney and the probate timeline, and close when the paperwork allows.
**Do we have to clean out the house first?** No. Take what you want to keep and leave the rest. We take care of what is left after closing.
**Several of us share the house. Can we still sell?** Yes. Everyone on the title signs, and we can send each person the same offer so the family can decide together.

### The call

Thanks for asking about selling your house. A family house can come with a lot to sort out, so I'll keep this simple. Is now a good time for a few questions?

1. Who is handling the house right now, and is anyone else on the title?
2. Is the house in your name yet, or is there an estate open that the sale goes through?
3. What has you thinking about selling it?
4. When would you like to have it sold?
5. What shape is the house in, and is anything still inside?
6. Do you have a number in mind for it?

### Videos to film

- Three ways to sell a house that came to you through family
- Cleaning out a family house before a sale: what to keep and what to leave
- Selling a house while an estate is still open: who signs and when

Outbound lists of the same seller: Probate, Obituary, Curative. Read from a deed: the seller on the deed is an estate, heirs or an executor.

## Needs work (repairs)

Covers: Major repairs, Code violations. A house that needs more work than the owner wants to take on, sometimes with a repair letter from the city.

- Who: An owner with a big repair list: an old roof, a foundation, water damage or years of put-off upkeep.
- Wants: To sell without paying for repairs, managing contractors or fixing it up for a listing.
- Worries about: What the work costs, a lowball offer, and the city's timeline on the repairs.

### Meta (one micro setup)

Callout, the first line and the first five seconds: Got a house that needs more work than you want to take on?
The one visual to film: a tarp on a roof.

- Primary text: Got a house that needs more work than you want to take on? We buy houses in your county as they are, from an old roof to a full redo, so you never have to fix a thing first. If your house is already listed with an agent, this is not for you.
- Primary text: Some houses need more work than anyone wants to take on. We buy them in your county as they are, with no repairs, no cleaning and no showings.
- Headlines: Sell it as it is; No repairs needed
- Description: Any condition, as it is

### Google search

Ad group situation_condition, final URL with ?a=repairs.

- Phrase and exact: sell house needing repairs, sell house with major repairs, sell a fixer upper
- Exact only: sell house with foundation problems, sell fire damaged house, sell house with code violations, sell house with water damage, sell hoarder house, sell house with mold

### The page (?a=repairs)

Headline: Sell a your county house that needs work, just as it is
Under it: From an old roof to a full redo, we buy houses as they are. No repairs, no cleaning.

- No repairs, no cleaning and no contractors
- We buy houses with any amount of work to do
- You pick the closing date

**Do I need to fix anything first?** No. We buy houses as they are, so there is nothing to fix or clean before you sell.
**The city sent a letter about repairs. Can you still buy it?** Yes. We buy houses with repair notices from the city, and the work becomes ours after closing.
**How do you price a house that needs a lot of work?** We look at what the house could sell for once it is fixed, take out the cost of the work, and show you how we got to the number.

### The call

Thanks for asking about selling your house. We buy houses as they are, so nothing needs fixing first. Is now a good time for a few questions?

1. What has you thinking about selling the house?
2. What work does it need, as far as you know?
3. Has the city or the county sent any letters about the house?
4. When would you like to have it sold?
5. Do you have a number in mind for it?

### Videos to film

- What a cash buyer looks at in a house that needs work
- Fix it first or sell it as it is? The math, side by side
- A repair letter from the city: what it means for a sale

Outbound lists of the same seller: Code Violation, Condemned. Read from a deed: the sale price was at or under 60% of the value.

## Rental with tenants (landlord)

Covers: Tired landlord. A rental house the owner is ready to stop managing, often with tenants still living in it.

- Who: A landlord with one or a few rentals, sometimes an owner who never meant to be one.
- Wants: To sell without turnover, repairs between tenants or a long empty stretch first.
- Worries about: Upsetting the tenants, the deposits and leases, and what a buyer pays for a house with people in it.

### Meta (one micro setup)

Callout, the first line and the first five seconds: Own a rental with tenants in it?
The one visual to film: a for rent sign in the yard.

- Primary text: Own a rental with tenants in it? We buy rental houses in your county with the tenants in place, so there is no turnover, no repairs and no showings to arrange. If your house is already listed with an agent, this is not for you.
- Primary text: Thinking about selling a rental house? We buy rentals in your county as they are, tenants and leases included, and you pick the closing date.
- Headlines: Sell a rental with tenants; No turnover, no showings
- Description: Rentals bought as they are

### Google search

Ad group situation_tenants, final URL with ?a=landlord.

- Phrase and exact: sell rental property, sell house with tenants, sell rental house
- Exact only: sell rental property with tenants, sell tenant occupied property, tired of being a landlord, sell investment property fast

### The page (?a=landlord)

Headline: Sell your your county rental with the tenants in place
Under it: No turnover, no repairs and no showings to arrange. You pick the closing date.

- We buy rentals with the tenants still living there
- No repairs or turnover between tenants
- You pick the closing date

**Do the tenants have to move out first?** No. We buy rentals with the tenants in place, and their leases come with the house.
**Will you buy a rental that needs work?** Yes. We buy rentals as they are, so there is nothing to fix or clean before you sell.
**What do you need to know about the rent?** The rent, when each lease ends and any deposits. We go over it together before we make an offer.

### The call

Thanks for asking about selling your house. I have a few quick questions about the house and the lease. Is now a good time?

1. What has you thinking about selling the rental?
2. Is it rented right now, and when does the lease end?
3. What does it rent for each month, and are the tenants paying on time?
4. When would you like to have it sold?
5. What shape is the house in, and is there any work it needs?
6. Do you have a number in mind for it?

### Videos to film

- Selling a rental with tenants in it: what happens to the lease
- Should you wait for a lease to end before you sell?

Outbound lists of the same seller: Tired Landlord. Read from a deed: the seller on the deed is a company, or held two or more houses.

## Empty house (vacant)

Covers: Vacant or out of town. A house nobody lives in, often owned by someone who lives out of town.

- Who: An owner paying to keep up a house they do not live in, sometimes from another state.
- Wants: To sell without trips back to the house, repairs or a clean-out.
- Worries about: Break-ins, weather damage, the yard, and the bills that keep coming on a house nobody uses.

### Meta (one micro setup)

Callout, the first line and the first five seconds: Own a house that's sitting empty?
The one visual to film: an overgrown front yard.

- Primary text: Own a house that's sitting empty? We buy houses in your county as they are, with no repairs, no clean-out and no trips to the house. If your house is already listed with an agent, this is not for you.
- Primary text: Is nobody living in the house right now? We buy houses in your county directly, even if you live out of town, and you choose the closing date.
- Headlines: Sell the empty house as it is; No trips to the house needed
- Description: Out of town is fine

### Google search

Ad group situation_vacant, final URL with ?a=vacant.

- Phrase and exact: sell vacant house, sell empty house, sell vacant property
- Exact only: sell abandoned house, sell a house i no longer live in, sell house out of state

### The page (?a=vacant)

Headline: Sell your empty your county house as it is
Under it: No repairs, no clean-out and no trips back to the house. You pick the closing date.

- No trips to the house needed
- No repairs, cleaning or utilities to turn back on
- You pick the closing date

**I live out of town. Can I still sell?** Yes. We can see the house without you there, and the closing paperwork can be signed from where you live.
**The utilities are off. Is that a problem?** No. We buy houses with the utilities off and can walk the house in daylight.

### The call

Thanks for asking about selling your house. Most of this can happen without you making a trip, so let me ask a few quick questions. Is now a good time?

1. How long has the house been empty?
2. What has you thinking about selling it now?
3. When would you like to have it sold?
4. What shape is the house in, and are the utilities on?
5. Do you have a number in mind for it?

### Videos to film

- What an empty house costs you every month
- Selling a house from out of town: how it works start to finish

Outbound lists of the same seller: Vacant, Out of State. Read from a deed: none reliable from a deed.

## Moving on (moving)

Covers: Relocation, Downsizing. An owner moving for work, for family or to a smaller place, who needs the house sold on their schedule.

- Who: Someone with a move date already set, or a long-time owner ready for a different house.
- Wants: A closing date that fits the move, with no showings to work around while packing.
- Worries about: Paying for two houses at once, and a buyer's loan falling through after the move.

### Meta (one micro setup)

Callout, the first line and the first five seconds: Moving, and need the house sold on your schedule?
The one visual to film: moving boxes by the front door.

- Primary text: Moving, and need the house sold on your schedule? We buy houses in your county as they are and close on the date that fits your move, with no showings to work around. If your house is already listed with an agent, this is not for you.
- Primary text: Starting somewhere new? We buy houses in your county directly, so you can skip the listing, the showings and the wait, and pick the day you close.
- Headlines: Sell before you move; Close on your moving date
- Description: You pick the closing date

### Google search

Ad group situation_relocation, final URL with ?a=moving.

- Phrase and exact: sell house relocating, sell house before moving, sell house moving out of state
- Exact only: sell house relocating for work, sell house fast for relocation, sell house to downsize, sell my house before i move

### The page (?a=moving)

Headline: Sell your your county house on your moving timeline
Under it: Close on the date that fits your move, with no showings to schedule around packing.

- You pick the closing date
- No showings to schedule around the move
- Leave behind anything you don't want to move

**Can I close after I have already moved?** Yes. We can close on a date after you move, and much of the paperwork can be signed from where you are.
**Do I have to empty the house before closing?** No. Take what you want to move and leave the rest.

### The call

Thanks for asking about selling your house. We work around your move, so let me ask a few quick questions. Is now a good time?

1. Where are you headed, and what has you thinking about selling?
2. When do you need to be moved, and when would you like to close?
3. Will anyone be living in the house after you move?
4. What shape is the house in?
5. Do you have a number in mind for it?

### Videos to film

- Selling a house before you move: the timeline that works
- Buy first or sell first when you move? The trade-offs

Outbound lists of the same seller: none. Read from a deed: an individual seller who owned the house 15 years or more.

## Co-owned house (coowned)

Covers: Divorce. A house owned by more than one person who now want different things: partners, siblings or a couple going separate ways.

- Who: Two or more owners on one title, who need a sale every owner can agree to.
- Wants: One simple, private sale with a fair split and no drawn-out listing to argue over.
- Worries about: Getting every owner to sign, the timing, and keeping the sale private.

### Meta (one micro setup)

Callout, the first line and the first five seconds: Selling a house you own with someone else?
The one visual to film: two sets of house keys on a counter.

- Primary text: Selling a house you own with someone else? We buy houses in your county with one simple offer everyone can look at, and a closing date that works for all of you. If your house is already listed with an agent, this is not for you.
- Primary text: When more than one person owns a house, a direct sale can keep things simple. We buy houses in your county as they are, with one offer and one closing date for everyone.
- Headlines: One offer, one closing date; A simple, private sale
- Description: As-is, on a date that works

### Google search

Ad group situation_coowned, final URL with ?a=coowned, in the campaign that takes no audience lists (relationship).

- Phrase and exact: sell house during divorce, selling house in divorce, sell jointly owned house
- Exact only: sell house with siblings, sell co owned house, how to sell a house owned by two people, sell house with ex

### The page (?a=coowned)

Headline: One simple sale for a your county house with more than one owner
Under it: One offer everyone can look at, and a closing date that works for every owner.

- The same offer goes to every owner
- No repairs, no showings and no listing to agree on
- A closing date that works for all of you

**Does every owner have to agree?** Yes. Everyone on the title signs before a sale can close, and we can send each owner the same offer.
**Can the money be split at closing?** Yes. The title company can pay each owner their share at closing.

### The call

Thanks for asking about selling your house. I'll keep this simple and can send the same details to every owner. Is now a good time for a few questions?

1. Who else is on the title, and is every owner ready to sell?
2. What has you thinking about selling now?
3. When would you like to have it sold?
4. What shape is the house in?
5. Do you have a number in mind, and would the other owners agree to it?

### Videos to film

- Selling a house you own with someone else: how the split works
- What happens when one owner wants to sell and the other does not

Outbound lists of the same seller: Divorce. Read from a deed: two or more seller names on the deed with different surnames.

## A date to sell by (deadline)

Covers: Pre-foreclosure, Tax delinquent. A house that has to be sold by a certain date, for reasons the ads never name.

- Who: An owner with a date on the calendar who needs a sale that closes on time.
- Wants: A buyer who closes on a known date, with no repairs, showings or loan to wait on.
- Worries about: Running out of time, being judged, and anyone who promises more than a buyer can deliver.

### Meta (one micro setup)

Callout, the first line and the first five seconds: Need the house sold by a set date? (a person reads it before it runs)
The one visual to film: a calendar with a date circled.

- Primary text: Need the house sold by a set date? We buy houses in your county as they are, with no repairs and no showings, and you pick the closing date. If your house is already listed with an agent, this is not for you.
- Primary text: Have a date the house needs to be sold by? We buy houses in your county directly, so there is no listing, no showings and no waiting on a buyer's loan.
- Headlines: Pick your closing date; Sell as it is, on your date
- Description: No repairs and no showings

### Google search

Ad group situation_foreclosure, final URL with ?a=deadline, in the campaign that takes no audience lists (financial).

- Phrase and exact: sell house before foreclosure, sell house in foreclosure, sell house behind on payments
- Exact only: can i sell my house in foreclosure, sell house with back taxes, sell house with tax lien, sell house before auction

The ad also carries: We buy houses. We are not a lender, a law firm or a loan modification service.

### The page (?a=deadline)

Headline: Sell your your county house as it is, on the date you pick
Under it: No repairs, no showings and no waiting on a buyer's loan. You pick the closing date.

- You pick the closing date
- No repairs and no showings
- No waiting on a buyer's loan

**Are you a lender or a loan company?** No. We are a home buying company. For questions about a loan or a court date, talk with a lawyer or a HUD-approved housing counselor.
**How fast can you close?** You pick the closing date. We work to that date and tell you right away if anything could change it.
**Does it cost anything to get an offer?** No. An offer costs nothing, and you do not have to take it.

Footer: We are a home buying company, not a lender, a law firm or a loan modification service, and not affiliated with your lender or any government agency.

### The call

Thanks for asking about selling your house. We work to the closing date you pick, so let me ask a few quick questions. Is now a good time?

1. Is there a date the house needs to be sold by?
2. What has you thinking about selling?
3. What shape is the house in?
4. Is there anything owed on the house that would be paid off at closing?
5. Do you have a number in mind for it?

### Videos to film

- How a cash sale closes on a set date
- Selling a house on a deadline: what to ask any buyer first

Outbound lists of the same seller: Foreclosure, Tax Delinquent, Liens. Read from a deed: none reliable from a deed.
