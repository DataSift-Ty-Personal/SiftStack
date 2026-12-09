"""The seven seller avatars: who sells a house to a company that buys houses, and the words each one meets on
every channel. Penn plans the ads with them, the intake tags each lead with one, the reports count by them,
and the lead manager opens the call with one.

Portable: standard library plus `from . import ...` (the community skills carry this file).

The usual eleven seller types become seven (USUAL_11 holds the pairs). Two types that get the same pitch are
one group to a buyer (big repairs and a repair letter from the city are both "sell it as it is"), and the ad
platforms forbid naming some of them: an ad may never mention age (downsizing is a move), a marriage (a
divorce is a house owned with someone else) or money trouble (a foreclosure or back taxes is a date the house
has to be sold by). One type is left out on purpose: an expired listing or a house for sale by its owner is
not worth the time, so it has no ad group and no setup, and its searches are negative keywords.

Anything about a death is the inherited avatar: probate, an estate, an executor, an heir, "that was my mom's,
she passed away", a funeral, a widow selling. A lead whose own words say so is an inherited house to the lead
manager whatever ad it came from (says_inherited), and those words win over every other avatar's.

One avatar is one Google ad group (its final URL carries ?a=<id>), one Meta micro setup (one ad set at the
micro daily, the avatar's callout as the first line of the text and the first five seconds of the video), one
landing page variant (chosen by ?a=<id>, saying what the ad's first line said) and one call opener for the
lead manager. A lead carries its avatar from the URL parameter, the ad set or ad group name, the keyword, the
form answers or its own words (for_lead), so every report can say which seller type each dollar found.

Every line here is about the house and the offer, never the person: no money, health, age, marriage or a
death. Meta's personal attributes policy forbids saying or implying the reader is in a situation, so a hook
that names the house's situation ("Selling an inherited house in Knox County?") is kept apart as hook_review:
compliance passes it with a warning and a person reads it before it runs. The co-owned and date groups echo
nothing on Google, the date page says plainly that the company is not a lender, a law firm or a loan
modification service, and nothing anywhere promises to stop or delay a sale.
"""
from __future__ import annotations

import re

from . import adsexport, compliance, copybank, keywords, textrules

GENERAL = "general"
ORDER = ["inherited", "repairs", "landlord", "vacant", "moving", "coowned", "deadline"]
DROPPED = ""        # USUAL_11's avatar for a seller type left out on purpose
USUAL_11 = [
    ("Inherited, probate or a death in the family", "inherited"),
    ("Tired landlord", "landlord"),
    ("Major repairs", "repairs"),
    ("Code violations", "repairs"),
    ("Relocation", "moving"),
    ("Downsizing", "moving"),
    ("Vacant or out of town", "vacant"),
    ("Divorce", "coowned"),
    ("Pre-foreclosure", "deadline"),
    ("Tax delinquent", "deadline"),
    ("Expired listing or FSBO", DROPPED),
]
DROPPED_WHY = ("left out on purpose: an expired listing or a house for sale by its owner is not worth the time, so "
               "there is no ad group or setup for it and its searches are negative keywords")
# An angle typed to Penn that names the dropped type ("ads for expired listings", "FSBO copy"): answered with
# DROPPED_WHY instead of copy for some other group.
DROPPED_RX = re.compile(r"\bfsbos?\b|\bfor sale by owner\b|\bby owner\b|\bexpired( listings?)?\b|\brelist\w*|"
                        r"\b(didn'?t|did not|won'?t|will not) sell\b|\bnot selling\b", re.I)
SENSITIVE = ("bereavement", "relationship", "financial")
DEADLINE_DISCLAIMER = ("We are a home buying company, not a lender, a law firm or a loan modification service, and not "
                       "affiliated with your lender or any government agency.")
GOOGLE_DISCLAIMER = copybank.NOT_A_LENDER
SAMPLE_PROFILE = {"service_area": {"counties": ["Knox"], "cities": ["Knoxville"], "state": "TN"}}
SAMPLE_AREA = "Knox County"
OPENER_TAIL = "I have a few quick questions so we can make you a fair offer. Is now a good time?"

AVATARS: dict[str, dict] = {
    "inherited": {
        "id": "inherited",
        "name": "Inherited house",
        "covers": ["Inherited, probate or a death in the family"],
        "situation": "A house that came to the seller through family, often after a parent or a spouse passed away "
                     "and with an estate to settle.",
        "who": "The heir, the executor, a surviving spouse, or the family member handling the house for everyone else.",
        "wants": "To be done with the house without cleaning it out, fixing it up or running showings from far away.",
        "worries": "Getting the family to agree, the court timeline, the cost of keeping the house, and being taken "
                   "advantage of.",
        "meta": {
            "hook": "Selling a family house nobody plans to live in?",
            "hook_review": "Selling an inherited house in {Area}?",
            "primary": [
                "Selling a family house nobody plans to live in? We buy houses in {Area} as they are, so nothing "
                "needs to be cleaned out, fixed or shown first. Take what you want, leave the rest, and pick the "
                "closing date.",
                "Is the house still full of furniture? We buy houses in {Area} as they are: leave what you don't "
                "want, skip the repairs and showings, and choose the closing date.",
            ],
            "headlines": ["Sell the house as it is", "No clean-out needed"],
            "description": "Leave behind what you don't want",
            "visual": "a room still full of old furniture",
        },
        "google": {
            "group": "situation_inherited",
            "phrase": ["sell inherited house", "sell inherited property", "sell house in probate", "sell estate house",
                       "sell house after death", "sell deceased parents house"],
            "exact": ["how to sell an inherited house", "selling a house in probate", "sell parents house",
                      "selling a house after a death in the family", "how to sell a house after a parent dies",
                      "selling a house after a spouse dies", "executor selling house"],
            "sensitive": "bereavement",
            "path2": "as-is",
            "disclaimer": "",
        },
        "landing": {
            "headline": "Sell an inherited house in {Area} as-is, on your timeline",
            "subhead": "Leave the furniture, skip the repairs and showings, and pick a closing date that works for "
                       "the family.",
            "bullets": ["Take what you want and leave the rest behind",
                        "We can work with your attorney and the probate timeline",
                        "One offer the whole family can look over together"],
            "faq": [
                {"q": "Can the house be sold while probate is still open?",
                 "a": "Often it can, with the executor's or the court's approval. We can work with your attorney and "
                      "the probate timeline, and close when the paperwork allows."},
                {"q": "Do we have to clean out the house first?",
                 "a": "No. Take what you want to keep and leave the rest. We take care of what is left after closing."},
                {"q": "Several of us share the house. Can we still sell?",
                 "a": "Yes. Everyone on the title signs, and we can send each person the same offer so the family can "
                      "decide together."},
            ],
            "disclaimer": "",
        },
        "call": {
            "opener": "Thanks for asking about selling {house}. A family house can come with a lot to sort out, so "
                      "I'll keep this simple. Is now a good time for a few questions?",
            "questions": [
                "Who is handling the house right now, and is anyone else on the title?",
                "Is the house in your name yet, or is there an estate open that the sale goes through?",
                "What has you thinking about selling it?",
                "When would you like to have it sold?",
                "What shape is the house in, and is anything still inside?",
                "Do you have a number in mind for it?",
            ],
        },
        "content": [
            "Three ways to sell a house that came to you through family",
            "Cleaning out a family house before a sale: what to keep and what to leave",
            "Selling a house while an estate is still open: who signs and when",
        ],
        "lists": ["Probate", "Obituary", "Curative"],
        "signals": ["the seller on the deed is an estate, heirs or an executor"],
        "launch_rank": 1,
    },
    "repairs": {
        "id": "repairs",
        "name": "Needs work",
        "covers": ["Major repairs", "Code violations"],
        "situation": "A house that needs more work than the owner wants to take on, sometimes with a repair letter "
                     "from the city.",
        "who": "An owner with a big repair list: an old roof, a foundation, water damage or years of put-off upkeep.",
        "wants": "To sell without paying for repairs, managing contractors or fixing it up for a listing.",
        "worries": "What the work costs, a lowball offer, and the city's timeline on the repairs.",
        "meta": {
            "hook": "Got a house that needs more work than you want to take on?",
            "hook_review": "",
            "primary": [
                "Got a house that needs more work than you want to take on? We buy houses in {Area} as they are, from "
                "an old roof to a full redo, so you never have to fix a thing first.",
                "Some houses need more work than anyone wants to take on. We buy them in {Area} as they are, with no "
                "repairs, no cleaning and no showings.",
            ],
            "headlines": ["Sell it as it is", "No repairs needed"],
            "description": "Any condition, as it is",
            "visual": "a tarp on a roof",
        },
        "google": {
            "group": "situation_condition",
            "phrase": ["sell house needing repairs", "sell house with major repairs", "sell a fixer upper"],
            "exact": ["sell house with foundation problems", "sell fire damaged house", "sell house with code violations",
                      "sell house with water damage", "sell hoarder house", "sell house with mold"],
            "sensitive": "",
            "path2": "as-is",
            "disclaimer": "",
        },
        "landing": {
            "headline": "Sell a {Area} house that needs work, just as it is",
            "subhead": "From an old roof to a full redo, we buy houses as they are. No repairs, no cleaning.",
            "bullets": ["No repairs, no cleaning and no contractors",
                        "We buy houses with any amount of work to do",
                        "You pick the closing date"],
            "faq": [
                {"q": "Do I need to fix anything first?",
                 "a": "No. We buy houses as they are, so there is nothing to fix or clean before you sell."},
                {"q": "The city sent a letter about repairs. Can you still buy it?",
                 "a": "Yes. We buy houses with repair notices from the city, and the work becomes ours after closing."},
                {"q": "How do you price a house that needs a lot of work?",
                 "a": "We look at what the house could sell for once it is fixed, take out the cost of the work, and "
                      "show you how we got to the number."},
            ],
            "disclaimer": "",
        },
        "call": {
            "opener": "Thanks for asking about selling {house}. We buy houses as they are, so nothing needs fixing "
                      "first. Is now a good time for a few questions?",
            "questions": [
                "What has you thinking about selling the house?",
                "What work does it need, as far as you know?",
                "Has the city or the county sent any letters about the house?",
                "When would you like to have it sold?",
                "Do you have a number in mind for it?",
            ],
        },
        "content": [
            "What a cash buyer looks at in a house that needs work",
            "Fix it first or sell it as it is? The math, side by side",
            "A repair letter from the city: what it means for a sale",
        ],
        "lists": ["Code Violation", "Condemned"],
        "signals": ["the sale price was at or under 60% of the value"],
        "launch_rank": 2,
    },
    "landlord": {
        "id": "landlord",
        "name": "Rental with tenants",
        "covers": ["Tired landlord"],
        "situation": "A rental house the owner is ready to stop managing, often with tenants still living in it.",
        "who": "A landlord with one or a few rentals, sometimes an owner who never meant to be one.",
        "wants": "To sell without turnover, repairs between tenants or a long empty stretch first.",
        "worries": "Upsetting the tenants, the deposits and leases, and what a buyer pays for a house with people "
                   "in it.",
        "meta": {
            "hook": "Own a rental with tenants in it?",
            "hook_review": "",
            "primary": [
                "Own a rental with tenants in it? We buy rental houses in {Area} with the tenants in place, so there "
                "is no turnover, no repairs and no showings to arrange.",
                "Thinking about selling a rental house? We buy rentals in {Area} as they are, tenants and leases "
                "included, and you pick the closing date.",
            ],
            "headlines": ["Sell a rental with tenants", "No turnover, no showings"],
            "description": "Rentals bought as they are",
            "visual": "a for rent sign in the yard",
        },
        "google": {
            "group": "situation_tenants",
            "phrase": ["sell rental property", "sell house with tenants", "sell rental house"],
            "exact": ["sell rental property with tenants", "sell tenant occupied property", "tired of being a landlord",
                      "sell investment property fast"],
            "sensitive": "",
            "path2": "rental",
            "disclaimer": "",
        },
        "landing": {
            "headline": "Sell your {Area} rental with the tenants in place",
            "subhead": "No turnover, no repairs and no showings to arrange. You pick the closing date.",
            "bullets": ["We buy rentals with the tenants still living there",
                        "No repairs or turnover between tenants",
                        "You pick the closing date"],
            "faq": [
                {"q": "Do the tenants have to move out first?",
                 "a": "No. We buy rentals with the tenants in place, and their leases come with the house."},
                {"q": "Will you buy a rental that needs work?",
                 "a": "Yes. We buy rentals as they are, so there is nothing to fix or clean before you sell."},
                {"q": "What do you need to know about the rent?",
                 "a": "The rent, when each lease ends and any deposits. We go over it together before we make an offer."},
            ],
            "disclaimer": "",
        },
        "call": {
            "opener": "Thanks for asking about selling {house}. I have a few quick questions about the house and the "
                      "lease. Is now a good time?",
            "questions": [
                "What has you thinking about selling the rental?",
                "Is it rented right now, and when does the lease end?",
                "What does it rent for each month, and are the tenants paying on time?",
                "When would you like to have it sold?",
                "What shape is the house in, and is there any work it needs?",
                "Do you have a number in mind for it?",
            ],
        },
        "content": [
            "Selling a rental with tenants in it: what happens to the lease",
            "Should you wait for a lease to end before you sell?",
        ],
        "lists": ["Tired Landlord"],
        "signals": ["the seller on the deed is a company, or held two or more houses"],
        "launch_rank": 3,
    },
    "vacant": {
        "id": "vacant",
        "name": "Empty house",
        "covers": ["Vacant or out of town"],
        "situation": "A house nobody lives in, often owned by someone who lives out of town.",
        "who": "An owner paying to keep up a house they do not live in, sometimes from another state.",
        "wants": "To sell without trips back to the house, repairs or a clean-out.",
        "worries": "Break-ins, weather damage, the yard, and the bills that keep coming on a house nobody uses.",
        "meta": {
            "hook": "Own a house that's sitting empty?",
            "hook_review": "",
            "primary": [
                "Own a house that's sitting empty? We buy houses in {Area} as they are, with no repairs, no clean-out "
                "and no trips to the house.",
                "Is nobody living in the house right now? We buy houses in {Area} directly, even if you live out of "
                "town, and you choose the closing date.",
            ],
            "headlines": ["Sell the empty house as it is", "No trips to the house needed"],
            "description": "Out of town is fine",
            "visual": "an overgrown front yard",
        },
        "google": {
            "group": "situation_vacant",
            "phrase": ["sell vacant house", "sell empty house", "sell vacant property"],
            "exact": ["sell abandoned house", "sell a house i no longer live in", "sell house out of state"],
            "sensitive": "",
            "path2": "as-is",
            "disclaimer": "",
        },
        "landing": {
            "headline": "Sell your empty {Area} house as it is",
            "subhead": "No repairs, no clean-out and no trips back to the house. You pick the closing date.",
            "bullets": ["No trips to the house needed",
                        "No repairs, cleaning or utilities to turn back on",
                        "You pick the closing date"],
            "faq": [
                {"q": "I live out of town. Can I still sell?",
                 "a": "Yes. We can see the house without you there, and the closing paperwork can be signed from where "
                      "you live."},
                {"q": "The utilities are off. Is that a problem?",
                 "a": "No. We buy houses with the utilities off and can walk the house in daylight."},
            ],
            "disclaimer": "",
        },
        "call": {
            "opener": "Thanks for asking about selling {house}. Most of this can happen without you making a trip, "
                      "so let me ask a few quick questions. Is now a good time?",
            "questions": [
                "How long has the house been empty?",
                "What has you thinking about selling it now?",
                "When would you like to have it sold?",
                "What shape is the house in, and are the utilities on?",
                "Do you have a number in mind for it?",
            ],
        },
        "content": [
            "What an empty house costs you every month",
            "Selling a house from out of town: how it works start to finish",
        ],
        "lists": ["Vacant", "Out of State"],
        "signals": ["none reliable from a deed"],
        "launch_rank": 4,
    },
    "moving": {
        "id": "moving",
        "name": "Moving on",
        "covers": ["Relocation", "Downsizing"],
        "situation": "An owner moving for work, for family or to a smaller place, who needs the house sold on their "
                     "schedule.",
        "who": "Someone with a move date already set, or a long-time owner ready for a different house.",
        "wants": "A closing date that fits the move, with no showings to work around while packing.",
        "worries": "Paying for two houses at once, and a buyer's loan falling through after the move.",
        "meta": {
            "hook": "Moving, and need the house sold on your schedule?",
            "hook_review": "",
            "primary": [
                "Moving, and need the house sold on your schedule? We buy houses in {Area} as they are and close on "
                "the date that fits your move, with no showings to work around.",
                "Starting somewhere new? We buy houses in {Area} directly, so you can skip the listing, the showings "
                "and the wait, and pick the day you close.",
            ],
            "headlines": ["Sell before you move", "Close on your moving date"],
            "description": "You pick the closing date",
            "visual": "moving boxes by the front door",
        },
        "google": {
            "group": "situation_relocation",
            "phrase": ["sell house relocating", "sell house before moving", "sell house moving out of state"],
            "exact": ["sell house relocating for work", "sell house fast for relocation", "sell house to downsize",
                      "sell my house before i move"],
            "sensitive": "",
            "path2": "moving",
            "disclaimer": "",
        },
        "landing": {
            "headline": "Sell your {Area} house on your moving timeline",
            "subhead": "Close on the date that fits your move, with no showings to schedule around packing.",
            "bullets": ["You pick the closing date",
                        "No showings to schedule around the move",
                        "Leave behind anything you don't want to move"],
            "faq": [
                {"q": "Can I close after I have already moved?",
                 "a": "Yes. We can close on a date after you move, and much of the paperwork can be signed from where "
                      "you are."},
                {"q": "Do I have to empty the house before closing?",
                 "a": "No. Take what you want to move and leave the rest."},
            ],
            "disclaimer": "",
        },
        "call": {
            "opener": "Thanks for asking about selling {house}. We work around your move, so let me ask a few quick "
                      "questions. Is now a good time?",
            "questions": [
                "Where are you headed, and what has you thinking about selling?",
                "When do you need to be moved, and when would you like to close?",
                "Will anyone be living in the house after you move?",
                "What shape is the house in?",
                "Do you have a number in mind for it?",
            ],
        },
        "content": [
            "Selling a house before you move: the timeline that works",
            "Buy first or sell first when you move? The trade-offs",
        ],
        "lists": [],
        "signals": ["an individual seller who owned the house 15 years or more"],
        "launch_rank": 5,
    },
    "coowned": {
        "id": "coowned",
        "name": "Co-owned house",
        "covers": ["Divorce"],
        "situation": "A house owned by more than one person who now want different things: partners, siblings or a "
                     "couple going separate ways.",
        "who": "Two or more owners on one title, who need a sale every owner can agree to.",
        "wants": "One simple, private sale with a fair split and no drawn-out listing to argue over.",
        "worries": "Getting every owner to sign, the timing, and keeping the sale private.",
        "meta": {
            "hook": "Selling a house you own with someone else?",
            "hook_review": "",
            "primary": [
                "Selling a house you own with someone else? We buy houses in {Area} with one simple offer everyone "
                "can look at, and a closing date that works for all of you.",
                "When more than one person owns a house, a direct sale can keep things simple. We buy houses in {Area} "
                "as they are, with one offer and one closing date for everyone.",
            ],
            "headlines": ["One offer, one closing date", "A simple, private sale"],
            "description": "As-is, on a date that works",
            "visual": "two sets of house keys on a counter",
        },
        "google": {
            "group": "situation_coowned",
            "phrase": ["sell house during divorce", "selling house in divorce", "sell jointly owned house"],
            "exact": ["sell house with siblings", "sell co owned house", "how to sell a house owned by two people",
                      "sell house with ex"],
            "sensitive": "relationship",
            "path2": "simple",
            "disclaimer": "",
        },
        "landing": {
            "headline": "One simple sale for a {Area} house with more than one owner",
            "subhead": "One offer everyone can look at, and a closing date that works for every owner.",
            "bullets": ["The same offer goes to every owner",
                        "No repairs, no showings and no listing to agree on",
                        "A closing date that works for all of you"],
            "faq": [
                {"q": "Does every owner have to agree?",
                 "a": "Yes. Everyone on the title signs before a sale can close, and we can send each owner the same "
                      "offer."},
                {"q": "Can the money be split at closing?",
                 "a": "Yes. The title company can pay each owner their share at closing."},
            ],
            "disclaimer": "",
        },
        "call": {
            "opener": "Thanks for asking about selling {house}. I'll keep this simple and can send the same details "
                      "to every owner. Is now a good time for a few questions?",
            "questions": [
                "Who else is on the title, and is every owner ready to sell?",
                "What has you thinking about selling now?",
                "When would you like to have it sold?",
                "What shape is the house in?",
                "Do you have a number in mind, and would the other owners agree to it?",
            ],
        },
        "content": [
            "Selling a house you own with someone else: how the split works",
            "What happens when one owner wants to sell and the other does not",
        ],
        "lists": ["Divorce"],
        "signals": ["two or more seller names on the deed with different surnames"],
        "launch_rank": 6,
    },
    "deadline": {
        "id": "deadline",
        "name": "A date to sell by",
        "covers": ["Pre-foreclosure", "Tax delinquent"],
        "situation": "A house that has to be sold by a certain date, for reasons the ads never name.",
        "who": "An owner with a date on the calendar who needs a sale that closes on time.",
        "wants": "A buyer who closes on a known date, with no repairs, showings or loan to wait on.",
        "worries": "Running out of time, being judged, and anyone who promises more than a buyer can deliver.",
        "meta": {
            "hook": "",
            "hook_review": "Need the house sold by a set date?",
            "primary": [
                "Need the house sold by a set date? We buy houses in {Area} as they are, with no repairs and no "
                "showings, and you pick the closing date.",
                "Have a date the house needs to be sold by? We buy houses in {Area} directly, so there is no listing, "
                "no showings and no waiting on a buyer's loan.",
            ],
            "headlines": ["Pick your closing date", "Sell as it is, on your date"],
            "description": "No repairs and no showings",
            "visual": "a calendar with a date circled",
        },
        "google": {
            "group": "situation_foreclosure",
            "phrase": ["sell house before foreclosure", "sell house in foreclosure", "sell house behind on payments"],
            "exact": ["can i sell my house in foreclosure", "sell house with back taxes", "sell house with tax lien",
                      "sell house before auction"],
            "sensitive": "financial",
            "path2": "as-is",
            "disclaimer": GOOGLE_DISCLAIMER,
        },
        "landing": {
            "headline": "Sell your {Area} house as it is, on the date you pick",
            "subhead": "No repairs, no showings and no waiting on a buyer's loan. You pick the closing date.",
            "bullets": ["You pick the closing date",
                        "No repairs and no showings",
                        "No waiting on a buyer's loan"],
            "faq": [
                {"q": "Are you a lender or a loan company?",
                 "a": "No. We are a home buying company. For questions about a loan or a court date, talk with a "
                      "lawyer or a HUD-approved housing counselor."},
                {"q": "How fast can you close?",
                 "a": "You pick the closing date. We work to that date and tell you right away if anything could "
                      "change it."},
                {"q": "Does it cost anything to get an offer?",
                 "a": "No. An offer costs nothing, and you do not have to take it."},
            ],
            "disclaimer": DEADLINE_DISCLAIMER,
        },
        "call": {
            "opener": "Thanks for asking about selling {house}. We work to the closing date you pick, so let me ask a "
                      "few quick questions. Is now a good time?",
            "questions": [
                "Is there a date the house needs to be sold by?",
                "What has you thinking about selling?",
                "What shape is the house in?",
                "Is there anything owed on the house that would be paid off at closing?",
                "Do you have a number in mind for it?",
            ],
        },
        "content": [
            "How a cash sale closes on a set date",
            "Selling a house on a deadline: what to ask any buyer first",
        ],
        "lists": ["Foreclosure", "Tax Delinquent", "Liens"],
        "signals": ["none reliable from a deed"],
        "launch_rank": 7,
    },
}

# The card for a lead with no avatar: the core ads (we buy houses, sell fast, as-is, no agent, value).
GENERAL_CARD: dict = {
    "id": GENERAL,
    "name": "General",
    "landing": {
        "headline": "Sell your {Area} house as-is, on the date you pick",
        "subhead": "We buy houses in any condition. Tell us about yours for a cash offer you can take or leave.",
        "bullets": ["No repairs, no cleaning and no showings", "No agent commission", "You pick the closing date"],
        "faq": [
            {"q": "Do I need to fix anything first?",
             "a": "No. We buy houses as they are, so there is nothing to fix or clean before you sell."},
            {"q": "How fast can you close?",
             "a": "You pick the closing date. We work to that date and tell you right away if anything could change it."},
        ],
        "disclaimer": "",
    },
    "call": {
        "opener": "Thanks for asking about selling {house}. " + OPENER_TAIL,
        "questions": [
            "What has you thinking about selling the house?",
            "When would you like to have it sold?",
            "What shape is the house in?",
            "Do you have a number in mind for it?",
        ],
    },
}

GROUPS = {a["google"]["group"]: aid for aid, a in AVATARS.items()}
LEGACY_GROUPS = {"situation_divorce": "coowned"}          # round 1's name for the co-owned group
CORE_GROUPS = ("core", "speed", "as_is", "no_agent", "valuation", "default")

# Family whose house usually comes to the seller ("that was my mom's"), and anyone whose death a seller mentions.
_ELDER = (r"(?:mom|mommy|momma|mama|mother|dad|daddy|papa|father|parents?|step(?:mom|mother|dad|father)|"
          r"grand(?:ma|mother|pa|father|parents?|mom|dad)|granny|nana|aunt|auntie|uncle)")
_KIN = r"(?:%s|husband|wife|spouse|partner|brother|sister|son|daughter|cousin|family member|loved one)" % _ELDER
_POSS = r"(?:'s|s'|s|')?"                     # mom's, moms, parents', parent's
_WHEN = r"(?:just\s+|recently\s+|suddenly\s+|unexpectedly\s+|finally\s+)?"
# "she passed" and "mom died" need a person in front: "the house passed inspection" and "the AC died" are not a death.
_PASSED_NOT = r"(?!\s+(?:the|an?|it|her|his|their|my|our|your|inspection|on\s+(?:the|an?|it|this|that|our|my|your)\b))"
INHERITED_WORDS = re.compile(
    r"\binherit\w*|\bprobat\w*|\bexecut(?:or|ors|rix)\b|\badministrat(?:or|rix) of\b|\bpersonal representative\b|"
    r"\bsuccessor trustee\b|\bletters (?:of administration|testamentary)\b|\bheirs?\b|\bheirship\b|\bintestate\b|"
    r"\b(?:no|without a|left a|in (?:the|her|his|their|a)|under (?:the|her|his|their)|per (?:the|her|his|their))\s+will\b|"
    r"\bpassed away\b|\bpassed (?:it |the house |the home |the property )?down\b|"
    r"\b(?:he|she|they|%(kin)s)\s+%(when)spassed\b%(pnot)s|"
    r"\b(?:he|she|they|%(kin)s)\s+%(when)sdied\b|\b(?:he|she|%(kin)s)\s+(?:is\s+)?(?:dying|dies)\b|"
    r"\bdeath (?:in the family|of (?:my|our|her|his|their)|certificate)\b|\bdate of death\b|\b%(kin)s%(poss)s death\b|"
    r"\bafter (?:the|his|her|their) death\b|\bdeceased\b|\bobituar\w*|\bfuneral\w*|\bwidow(?:ed|er|s)?\b|\bbereave\w*|"
    r"\bhospice\b|\b(?:my|our)\s+late\b|\blost (?:my|our) %(kin)s\b|"
    r"\bleft (?:me|us) (?:the|her|his|their|this|that) (?:house|home|property)\b|"
    r"\bleft (?:it|the house|the home|the property) to (?:me|us|my|our)\b|"
    r"\bfamily (?:house|home|property|farm|place)\b|(?<!real )(?<!real-)\bestates?\b|"
    r"\b(?:my|our)\s+(?:late\s+)?%(elder)s%(poss)s\s+(?:old\s+)?(?:house|home|place|property)\b|"
    r"\b%(elder)s(?:'s|s'|s|')\s+(?:old\s+)?(?:house|home|place|property)\b|"
    r"\b(?:was|belonged to)\s+(?:my|our)\s+(?:late\s+)?%(elder)s%(poss)s"
    r"(?!(?:'s|s'|s|')?\s+(?:idea|choice|decision|suggestion|call)\b)"
    % {"kin": _KIN, "elder": _ELDER, "poss": _POSS, "when": _WHEN, "pnot": _PASSED_NOT}, re.I)

# Words that say which seller a lead is, as it types them or a keyword carries them. Broad on purpose: a lead's
# own words decide only when no URL parameter, ad set, keyword or form answer did, and the inherited words (a
# death, a probate, an estate) win over every other avatar's wherever they sit in the text.
ALIASES: dict[str, re.Pattern] = {
    "inherited": INHERITED_WORDS,
    "landlord": re.compile(r"\blandlords?\b|\btenants?\b|\brentals?\b|\brenters?\b|\bleases?\b|\bleased\b|\bfor rent\b|"
                           r"\binvestment property\b", re.I),
    "repairs": re.compile(
        r"\bneeds? (a lot of |lots of |major |big |serious |a ton of )?(work|repairs)\b|\b(major|big|lots of|many) repairs?\b|"
        r"\bfixer\b|\bcode (violation|enforcement)\w*|\bcondemn\w*|\bfire damage\w*|\bfoundation (problem|issue|crack|repair)\w*|"
        r"\bmold\b|\bwater damage\w*|\bhoard\w*|\bnew roof\b|\broof leak\w*|\bleaky roof\b", re.I),
    "moving": re.compile(r"\bmoving\b|\bmov(e|ed|es) (out of state|away|across the country|for work)\b|\brelocat\w*|"
                         r"\bjob transfer\b|\btransferred\b|\bdownsiz\w*", re.I),
    "vacant": re.compile(r"\bvacant\b|\bempty\b|\b(nobody|no one|no-one) (lives|living|is living|has lived)\b|"
                         r"\bunoccupied\b|\bout of town\b|\bliv(e|es|ing) out of state\b", re.I),
    "coowned": re.compile(r"\bdivorc\w*|\bseparat(ed|ion)\b|\bco-?\s?own\w*|\bown(ed|s)? (it )?with someone else\b|"
                          r"\bsiblings?\b|\bmy ex\b|\bex[- ](wife|husband|spouse)\b|\bjointly\b", re.I),
    "deadline": re.compile(
        r"\bset date\b|\bdate to sell (it )?by\b|\bby a (set|certain|specific) date\b|\bdeadline\b|\bforeclos\w*|"
        r"\bbehind on\b|\bback taxes\b|\btax (sale|lien|delinquen\w*)\b|\bliens?\b|\bauction\w*|\btrustee sale\b|"
        r"\bsale date\b|\bmissed (payments?|mortgage payments?)\b|\bnotice of default\b", re.I),
}
# Stricter words for an angle someone types to Penn ("ad copy for inherited houses"): only words that name the
# seller, never the words the core groups use ("as-is no repairs" stays the as-is group, "any condition" the
# condition angle).
ANGLE_RX: dict[str, re.Pattern] = {
    "inherited": re.compile(r"\binherit\w*|\bprobat\w*|\bexecutor\b|\bheirs?\b|\bfamily house\b|(?<!real )\bestates?\b|"
                            r"\bdeath\b|\bdeceased\b|\bpassed away\b|\bwidow\w*", re.I),
    "landlord": re.compile(r"\brentals?\b|\btenants?\b|\blandlords?\b", re.I),
    "repairs": re.compile(r"\bneeds? (a lot of |lots of |major |big )?work\b|\b(major|big) repairs?\b|\bneeds? repairs\b|"
                          r"\bfixer\b|\bcode violation\w*", re.I),
    "moving": re.compile(r"\bmoving\b|\bmove\b|\brelocat\w*|\bdownsiz\w*", re.I),
    "vacant": re.compile(r"\bvacant\b|\bempty\b|\bnobody lives\b|\bout of town\b", re.I),
    "coowned": re.compile(r"\bco-?\s?own\w*|\bdivorc\w*|\bseparat\w*|\bsomeone else\b|\bsiblings?\b|\bjointly\b", re.I),
    "deadline": re.compile(r"\bset date\b|\bdate to sell\b|\bsold by\b|\bdeadline\b|\bforeclos\w*|\bbehind on\b|"
                           r"\bback taxes\b|\btax sale\b|\bauction\w*", re.I),
}
SHORT_ANGLES = {"inherited": "inherited", "probate": "inherited", "estate": "inherited", "death": "inherited",
                "family house": "inherited", "rental": "landlord", "rentals": "landlord", "empty": "vacant",
                "needs work": "repairs", "moving": "moving", "co-owned": "coowned", "coowned": "coowned",
                "co owned": "coowned", "a date": "deadline"}
# The Meta instant form's answers that name an avatar, in the order the contract reads them.
ANSWERS = (
    ("occupancy", {"tenants": "landlord", "it's vacant": "vacant", "its vacant": "vacant", "vacant": "vacant"}),
    ("owner", {"i'm handling it for family or an estate": "inherited", "im handling it for family or an estate": "inherited"}),
    ("condition", {"needs a lot of work": "repairs", "needs major repairs": "repairs"}),
)
NAME_KEYS = ("utm_content", "utm_campaign", "adset_name", "ad_set_name", "ad_set", "adset", "ad_group_name",
             "adgroup_name", "ad_group", "adgroup", "campaign_name", "campaign", "ad_name")
KEYWORD_KEYS = ("keyword", "search_term", "utm_term")
REQUIRED = ("id", "name", "covers", "situation", "who", "wants", "worries", "meta", "google", "landing", "call",
            "content", "lists", "signals", "launch_rank")
# A call line never assumes what nobody said: a death, a divorce, a loss.
ASSUMES = re.compile(r"\b(passed( away)?|death|died|deceased|divorc\w*|your loss|condolence\w*|funeral|"
                     r"late (mother|father|mom|dad|husband|wife|parents?))\b", re.I)
AVOID_PROBATE = re.compile(r"\b(avoid|skip|get around|bypass)\w* (the )?probate\b", re.I)


# ---------------------------------------------------------------------- lookups
def _norm(value) -> str:
    return str(value if value is not None else "").strip().lower()


def _first(value):
    """A form answer or a tag as one value: Meta sends lists ({"values": ["Tenants"]})."""
    if isinstance(value, (list, tuple)):
        return value[0] if value else ""
    if isinstance(value, dict):
        for k in ("value", "values", "answer"):
            if k in value:
                return _first(value[k])
        return ""
    return value if value is not None else ""


def _clean_text(text) -> str:
    return " ".join(str(text or "").replace(chr(0x2019), "'").replace(chr(0x2018), "'").split())


def _fill(text: str, area: str) -> str:
    return (text or "").replace("{Area}", area or "your area")


def get(avatar_id: str) -> dict:
    """One avatar's entry. KeyError for an unknown id (GENERAL included: it has a card, not an entry)."""
    key = _norm(avatar_id)
    if key not in AVATARS:
        raise KeyError(avatar_id)
    return AVATARS[key]


def card(avatar_id: str) -> dict:
    """An avatar's entry, or the general card for GENERAL and anything unknown."""
    return AVATARS.get(_norm(avatar_id)) or GENERAL_CARD


def names() -> dict[str, str]:
    out = {aid: AVATARS[aid]["name"] for aid in ORDER}
    out[GENERAL] = "General"
    return out


def name_of(avatar_id: str) -> str:
    return names().get(_norm(avatar_id), "General")


def url_param(avatar_id: str) -> str:
    key = _norm(avatar_id)
    return "a=%s" % key if key in AVATARS else ""


def google_group(avatar_id: str) -> str:
    key = _norm(avatar_id)
    return AVATARS[key]["google"]["group"] if key in AVATARS else "core"


def avatar_for_group(group: str) -> str:
    key = _norm(group)
    return GROUPS.get(key) or LEGACY_GROUPS.get(key) or GENERAL


def sensitive(avatar_id: str) -> str:
    key = _norm(avatar_id)
    return (AVATARS[key]["google"].get("sensitive") or "") if key in AVATARS else ""


def ranked(sizing: dict | None = None) -> list[str]:
    """The launch order. With sizing["shares"] ({id: share}) the largest share first, ties in ORDER; ids with no
    share keep ORDER after them. Without sizing, ORDER."""
    shares = sizing.get("shares") if isinstance(sizing, dict) else None
    shares = shares if isinstance(shares, dict) else {}
    have: dict[str, float] = {}
    for aid in ORDER:
        v = shares.get(aid)
        if isinstance(v, bool) or v is None:
            continue
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if f == f:                      # NaN is no share
            have[aid] = f
    out = sorted(have, key=lambda a: (-have[a], ORDER.index(a)))
    return out + [a for a in ORDER if a not in have]


def rank_basis(sizing: dict | None = None) -> str:
    """Where the launch order came from, in words."""
    if not isinstance(sizing, dict) or not any(a in (sizing.get("shares") or {}) for a in ORDER):
        return "default order, no market data yet"
    n = sizing.get("readable") if isinstance(sizing.get("readable"), (int, float)) else sizing.get("sample")
    where = str(sizing.get("county") or "").strip() or "the market"
    when = str(sizing.get("as_of") or "").strip()
    try:
        count = "%s investor purchases" % "{:,}".format(int(n))
    except (TypeError, ValueError):
        count = "investor purchases"
    return "ranked from %s in %s%s" % (count, where, (" (as of %s)" % when) if when else "")


# ---------------------------------------------------------------------- what a lead is
def _earliest(text: str, table: dict[str, re.Pattern]) -> str:
    t = _clean_text(text)
    if not t:
        return ""
    best, pos = "", None
    for aid in ORDER:
        m = table[aid].search(t)
        if m and (pos is None or m.start() < pos):
            best, pos = aid, m.start()
    return best


def avatar_of_words(text: str) -> str:
    """The avatar a lead's own words, a keyword or a search term name, or "". Words about a death, a probate or
    an estate make it inherited wherever they sit; otherwise the earliest match wins."""
    if says_inherited(text):
        return "inherited"
    return _earliest(text, ALIASES)


def says_inherited(text) -> bool:
    """True when the words are about a death, a probate, an estate or a family house ("that was my mom's, she
    passed away", "I'm the executor", "my husband died last year"). The lead manager opens such a lead as an
    inherited house whatever ad it came from."""
    t = _clean_text(text)
    return bool(t) and bool(INHERITED_WORDS.search(t))


def dropped(text: str) -> bool:
    """True when an angle typed to Penn names the seller type left out (an expired listing, a house for sale by
    its owner) and no avatar: such an ask is answered with DROPPED_WHY, never with another group's copy."""
    t = _clean_text(text)
    return bool(t) and bool(DROPPED_RX.search(t)) and not match_angle(t)


def _from_name(value) -> str:
    """An avatar from a tag or a name: an id, an ad group, an avatar's name or an alias inside it."""
    raw = _clean_text(_first(value))
    if not raw:
        return ""
    key = raw.lower()
    if key in AVATARS:
        return key
    g = avatar_for_group(key)
    if g != GENERAL:
        return g
    best, pos = "", None
    for aid in ORDER:
        a = AVATARS[aid]
        for needle in (a["name"].lower(), a["google"]["group"]):
            i = key.find(needle)
            if i >= 0 and (pos is None or i < pos):
                best, pos = aid, i
        m = re.search(r"\b%s\b" % re.escape(aid), key)
        if m and (pos is None or m.start() < pos):
            best, pos = aid, m.start()
    return best or avatar_of_words(raw)


def _from_answers(answers) -> str:
    if not isinstance(answers, dict):
        return ""
    low = {_norm(k): v for k, v in answers.items()}
    for key, table in ANSWERS:
        val = _clean_text(_first(low.get(key))).lower().rstrip(".")
        if val in table:
            return table[val]
    return ""


def for_lead(attribution: dict | None = None, answers: dict | None = None, keyword: str = "", text: str = "") -> str:
    """The avatar a lead belongs to. Order: the URL parameter ("avatar" or "a"); then utm_content, utm_campaign
    and the ad set or ad group name; then the keyword or search term; then the Meta form answers; then the
    lead's own words; else GENERAL."""
    attr = {_norm(k): v for k, v in (attribution or {}).items()} if isinstance(attribution, dict) else {}
    for key in ("avatar", "a"):
        aid = _norm(_first(attr.get(key)))
        if aid in AVATARS:
            return aid
    for key in NAME_KEYS:
        got = _from_name(attr.get(key))
        if got:
            return got
    for kw in (keyword,) + tuple(attr.get(k) for k in KEYWORD_KEYS):
        got = avatar_of_words(_first(kw))
        if got:
            return got
    got = _from_answers(answers)
    if got:
        return got
    return avatar_of_words(text) or GENERAL


def match_angle(text: str) -> str:
    """The avatar an angle typed to Penn names ("inherited", "a rental", "probate"), or "" when it names none,
    so the core groups and angles keep their own words."""
    t = _clean_text(text).lower().strip(" .,!?")
    if not t:
        return ""
    if t in SHORT_ANGLES:
        return SHORT_ANGLES[t]
    if t in AVATARS:
        return t
    for aid in ORDER:
        if t == AVATARS[aid]["name"].lower():
            return aid
    return _earliest(t, ANGLE_RX)


# ---------------------------------------------------------------------- the words on each channel
def callout(avatar_id: str, area: str = "", *, use_review_hook: bool = False) -> tuple[str, bool]:
    """The avatar's first line on Meta, filled in, and whether a person reads it first: True when only the
    person-reads-first hook exists, or when it is asked for."""
    m = get(avatar_id)["meta"]
    clean, rev = m.get("hook") or "", m.get("hook_review") or ""
    if clean and not (use_review_hook and rev):
        return _fill(clean, area), False
    return _fill(rev or clean, area), bool(rev)


def meta_copy(avatar_id: str, area: str, *, use_review_hook: bool = False, disqualifier: bool = True) -> dict:
    """One avatar's Meta lines with the place filled in: the hook, two primary texts (the first sentence of the
    first is the hook; it carries the disqualifier line), two headlines of 40 characters or fewer, the
    description, the one visual, and review (True when a person reads it first)."""
    a = get(avatar_id)
    m = a["meta"]
    area = area or "your area"
    hook, review = callout(avatar_id, area, use_review_hook=use_review_hook)
    prim = [_fill(p, area) for p in m["primary"]]
    if prim:
        first = copybank.hook(prim[0])
        if first != hook:
            prim[0] = ("%s %s" % (hook, prim[0][len(first):].strip())).strip()
        if disqualifier:
            prim[0] = "%s %s" % (prim[0], copybank.DISQUALIFIER)
    return {"avatar": a["id"], "name": a["name"], "hook": hook, "hook_review": _fill(m.get("hook_review") or "", area),
            "primary": prim, "headlines": [_fill(h, area) for h in m["headlines"]],
            "description": _fill(m["description"], area), "visual": m["visual"], "review": review,
            "cta": copybank.CTA["primary"]}


def landing(avatar_id: str, profile: dict | None, *, area: str = "") -> dict:
    """The landing page variant for an avatar (GENERAL and unknown ids get the general card), the market filled
    in (area, else the profile's first county or city): headline, subhead, three bullets, the FAQ and a
    disclaimer ("" unless the page needs one)."""
    c = card(avatar_id)
    area = area or copybank.area_of(profile or {}) or "your area"
    lp = c["landing"]
    return {"avatar": c["id"], "name": c["name"], "market": area, "headline": _fill(lp["headline"], area),
            "subhead": _fill(lp["subhead"], area), "bullets": [_fill(b, area) for b in lp["bullets"]],
            "faq": [{"q": _fill(f["q"], area), "a": _fill(f["a"], area)} for f in lp["faq"]],
            "disclaimer": lp.get("disclaimer") or ""}


def call_opener(avatar_id: str, street: str = "") -> dict:
    """How the lead manager opens the call and what to ask: motivation, timeline, condition and price, plus
    the avatar's own. Never assumes a death or a divorce."""
    c = card(avatar_id)
    s = " ".join(str(street or "").split())
    house = ("the house on %s" % s) if s else "your house"
    return {"avatar": c["id"], "name": c["name"], "opener": c["call"]["opener"].replace("{house}", house),
            "questions": list(c["call"]["questions"])}


# ---------------------------------------------------------------------- the checks
def _findings(line: str, channel: str) -> list:
    extra: dict = {}
    if channel in ("meta_ad", "meta_headline"):
        extra["in_housing_category"] = True
    if channel == "meta_ad":
        extra["hook"] = copybank.hook(line)
    return compliance.check(line, channel, extra=extra)


def _say(aid: str, what: str, findings, line: str) -> list[str]:
    return ["%s %s: %s ('%s')" % (aid, what, f, line[:90]) for f in findings]


def _meta_problems(aid: str) -> list[str]:
    a = AVATARS[aid]
    m = a["meta"]
    out: list[str] = []
    if not (m.get("hook") or m.get("hook_review")):
        out.append("%s: no Meta hook" % aid)
    for key, strict in (("hook", True), ("hook_review", False)):
        if not m.get(key):
            continue
        line = _fill(m[key], SAMPLE_AREA)
        if len(line) > compliance.LIMITS["meta_hook"]:
            out.append("%s meta %s runs past %d characters" % (aid, key, compliance.LIMITS["meta_hook"]))
        fs = _findings(line, "meta_ad")
        out += _say(aid, "meta %s" % key, fs if strict else compliance.blocking(fs), line)
    for raw in m["primary"]:
        if "{Area}" not in raw:
            out.append("%s meta primary carries no {Area}: '%s'" % (aid, raw[:60]))
    if len(m["primary"]) != 2 or len(m["headlines"]) != 2:
        out.append("%s meta needs two primary texts and two headlines" % aid)
    variants = [(meta_copy(aid, SAMPLE_AREA), True)]
    if m.get("hook") and m.get("hook_review"):
        variants.append((meta_copy(aid, SAMPLE_AREA, use_review_hook=True), False))
    for cp, strict in variants:
        tag = "" if strict else " (person-reads-first hook)"
        if cp["primary"] and not cp["primary"][0].startswith(cp["hook"]):
            out.append("%s meta primary 1%s does not open with the hook" % (aid, tag))
        for n, line in enumerate(cp["primary"], start=1):
            if len(copybank.hook(line)) > compliance.LIMITS["meta_hook"]:
                out.append("%s meta primary %d%s: the first sentence runs past 125 characters" % (aid, n, tag))
            if re.search(r"\{\w+\}", line):
                out.append("%s meta primary %d%s: a placeholder left in" % (aid, n, tag))
            fs = _findings(line, "meta_ad")
            out += _say(aid, "meta primary %d%s" % (n, tag), fs if strict else compliance.blocking(fs), line)
        if strict:
            for line in cp["headlines"] + [cp["description"]]:
                if textrules.length(line) > copybank.META_HEADLINE_MAX:
                    out.append("%s meta headline over %d characters: '%s'" % (aid, copybank.META_HEADLINE_MAX, line))
                out += _say(aid, "meta headline", _findings(line, "meta_headline"), line)
    if not m.get("visual"):
        out.append("%s: no visual named" % aid)
    return out


def _google_problems(aid: str) -> list[str]:
    g = AVATARS[aid]["google"]
    group = g["group"]
    out: list[str] = []
    if g.get("sensitive", "") not in ("",) + SENSITIVE:
        out.append("%s google: unknown sensitive category '%s'" % (aid, g.get("sensitive")))
    if group not in copybank.GOOGLE_GROUPS:
        return out + ["%s google: the copy bank has no ad group %s" % (aid, group)]
    if g.get("path2") != copybank.GOOGLE_GROUPS[group]["path2"]:
        out.append("%s google: path2 '%s' is not the copy bank's '%s'" % (aid, g.get("path2"),
                                                                        copybank.GOOGLE_GROUPS[group]["path2"]))
    for place in ("Knoxville", copybank.LONG_PLACE):
        ad = copybank.rsa_for(group, place, SAMPLE_AREA, "TN")
        out += ["%s google %s (%s): %s" % (aid, group, place, p)
                for p in adsexport.check_rsa(ad["headlines"], ad["descriptions"], ad["path1"], ad["path2"])]
        for line in ad["headlines"] + ad["descriptions"]:
            out += _say(aid, "google %s" % group, compliance.blocking(compliance.check(line, "google_ad")), line)
            if g.get("sensitive") in ("relationship", "financial") and compliance.LIST_WORDS.search(line):
                out.append("%s google %s echoes the situation ('%s'); this group echoes nothing" % (aid, group, line))
    if not g.get("phrase") or not g.get("exact"):
        out.append("%s google: needs phrase and exact seeds" % aid)
    for kw in list(g.get("phrase") or []) + list(g.get("exact") or []):
        if re.search(r"[^a-z0-9 ]", kw) or kw != " ".join(kw.split()):
            out.append("%s google seed '%s': lowercase letters, digits and single spaces only" % (aid, kw))
        hit = keywords.negative_hit(kw)
        if hit:
            out.append("%s google seed '%s' is blocked by the negative '%s'" % (aid, kw, hit))
        if keywords.trademark_hit(kw):
            out.append("%s google seed '%s' carries a trademark" % (aid, kw))
    if g.get("disclaimer"):
        d = g["disclaimer"]
        if textrules.length(d) > adsexport.DESC_MAX:
            out.append("%s google disclaimer over %d characters" % (aid, adsexport.DESC_MAX))
        out += _say(aid, "google disclaimer", compliance.blocking(compliance.check(d, "google_ad")), d)
    if aid == "deadline" and not g.get("disclaimer"):
        out.append("deadline google: the not-a-lender line is missing")
    return out


def _landing_problems(aid: str) -> list[str]:
    lp = landing(aid, SAMPLE_PROFILE)
    out: list[str] = []
    if len(lp["bullets"]) != 3:
        out.append("%s landing: three bullets, not %d" % (aid, len(lp["bullets"])))
    if not 2 <= len(lp["faq"]) <= 4:
        out.append("%s landing: two to four questions, not %d" % (aid, len(lp["faq"])))
    lines = [lp["headline"], lp["subhead"]] + lp["bullets"] + [x for f in lp["faq"] for x in (f["q"], f["a"])]
    if lp["disclaimer"]:
        lines.append(lp["disclaimer"])
    for line in lines:
        out += _say(aid, "landing", compliance.blocking(compliance.check(line, "landing_page")), line)
        if AVOID_PROBATE.search(line):
            out.append("%s landing promises a way around probate: '%s'" % (aid, line[:80]))
        if re.search(r"\{\w+\}", line):
            out.append("%s landing: a placeholder left in ('%s')" % (aid, line[:80]))
    page = compliance.check(lp["headline"] + ". " + lp["subhead"], "landing_page",
                            extra={"headline": lp["headline"], "subhead": lp["subhead"], "market": SAMPLE_AREA})
    out += _say(aid, "landing", [f for f in page if f.rule in ("PAGE-H1", "PAGE-H1-MARKET", "PAGE-SUBHEAD")], lp["headline"])
    if aid == "inherited" and not any("work with your attorney and the probate timeline" in b for b in lp["bullets"]):
        out.append("inherited landing: says nothing about working with the attorney and the probate timeline")
    if aid == "deadline" and lp["disclaimer"] != DEADLINE_DISCLAIMER:
        out.append("deadline landing: the not-a-lender disclaimer is missing")
    return out


def _call_problems(aid: str) -> list[str]:
    c = call_opener(aid, "123 Example St")
    out: list[str] = []
    if not 4 <= len(c["questions"]) <= 6:
        out.append("%s call: four to six questions, not %d" % (aid, len(c["questions"])))
    for line in [c["opener"]] + c["questions"]:
        out += ["%s call: %s ('%s')" % (aid, p, line[:80]) for p in textrules.common_problems(line)]
        if ASSUMES.search(line):
            out.append("%s call assumes what nobody said ('%s')" % (aid, ASSUMES.search(line).group(0)))
        if re.search(r"\{\w+\}", line):
            out.append("%s call: a placeholder left in ('%s')" % (aid, line[:80]))
    return out


def problems() -> list[str]:
    """Every line checked on its own channel: the Meta hooks and primary texts (meta_ad), headlines and
    descriptions (meta_headline), the Google group's ads (google_ad, through the copy bank) and seeds, the
    landing text (landing_page), the call lines and the video topics. Empty means clean."""
    out: list[str] = []
    if sorted(AVATARS) != sorted(ORDER) or len(ORDER) != 7:
        out.append("the avatar ids are not the fixed seven")
    if len(USUAL_11) != 11 or any(aid != DROPPED and aid not in AVATARS for _u, aid in USUAL_11):
        out.append("USUAL_11 must hold eleven pairs, each naming one of the seven or left out on purpose")
    if {aid for _u, aid in USUAL_11 if aid != DROPPED} != set(ORDER):
        out.append("USUAL_11 must name every one of the seven")
    for usual, aid in USUAL_11:
        if aid != DROPPED and usual not in AVATARS[aid]["covers"]:
            out.append("%s: covers does not name '%s'" % (aid, usual))
    for rank, aid in enumerate(ORDER, start=1):
        a = AVATARS.get(aid) or {}
        missing = [k for k in REQUIRED if k not in a]
        if missing:
            out.append("%s is missing %s" % (aid, ", ".join(missing)))
            continue
        if a["id"] != aid or a["launch_rank"] != rank:
            out.append("%s: id or launch_rank out of step with ORDER" % aid)
        out += _meta_problems(aid)
        out += _google_problems(aid)
        out += _landing_problems(aid)
        out += _call_problems(aid)
        if not 2 <= len(a["content"]) <= 3:
            out.append("%s: two or three video topics, not %d" % (aid, len(a["content"])))
        for topic in a["content"]:
            out += _say(aid, "video topic", compliance.blocking(compliance.check(topic, "video_title")), topic)
            out += ["%s video topic: %s ('%s')" % (aid, p, topic) for p in textrules.common_problems(topic)]
        for line in [a["name"], a["situation"], a["who"], a["wants"], a["worries"]] + list(a["covers"]) + list(a["signals"]):
            out += ["%s: %s ('%s')" % (aid, p, line[:80]) for p in textrules.common_problems(line)]
    out += _landing_problems(GENERAL)
    out += _call_problems(GENERAL)
    return out
