"""Content and video for a local home buyer: the seller topic bank, the month's calendar, one video planned
end to end on paper, a past seller's story told with permission, and a local page held to the doorway rule.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

The house rules it follows (the house video standards and the seller copy rules, contextualized for homeowners):
- Name the county and the city on purpose: the viewer searched for them. Titles, descriptions, chapters
  and the spoken lines carry the place.
- Grounding: nothing here invents a number. Every local figure is a slot ("[local fact: ...; source: ...]")
  until a person fills it from the named source, and a draft that brings in a number its source does not
  say is sent back to the template (ungrounded_numbers).
- Seller copy: every public line passes compliance.check for its channel; a BLOCK never ships. Situations
  (probate, a lien, a divorce, a foreclosure) are explained in neutral third person and never said to be
  the viewer's own; a foreclosure is explained, never promised to stop.
- The long-form skeleton scaled to 6 to 12 minutes: hook, promise (with the soft push near the start),
  the steps, the local specifics, the objections, one ask at the close. Anchor lines are what the speaker
  riffs from; only figures are exact.
- Real over drawn: real screens and real places, a coded card only where nothing real exists, never a
  generated face or a cloned voice. Homeowner privacy is stricter than an investor's: house numbers,
  street signs, plates, documents, family photos and neighbors are blurred or kept out of frame.
- A past seller's story needs their written permission: first name and town only, never the street, the
  price or why they sold.
- A local page must carry real local substance; one that reads as another page with the place swapped is
  refused (Google's doorway policy), checked with pagecheck on place-masked text.

This module only plans and drafts on paper. A person films, edits, approves and publishes.
"""
from __future__ import annotations

import html
import math
import re
from datetime import date, timedelta

from . import compliance, cutplan, gsc, pagecheck, schema_ld, textrules, ytmeta

WPM = 150                          # spoken words a minute the outline is budgeted on
SHARES = (("hook", 0.05), ("promise", 0.07), ("steps", 0.45), ("local", 0.20), ("objections", 0.15), ("ask", 0.08))
SLOT = "[local fact: %s; source: %s]"
SLOT_RX = re.compile(r"\[local fact: ([^;\]]+); source: ([^\]]+)\]")
NUM_RX = re.compile(r"\d[\d,]*(?:\.\d+)?")
CTA_LABEL = "Get my offer"
GBP_CTAS = ("CALL", "LEARN_MORE")   # the Business Profile post buttons this plan uses (localPosts actionType)

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "the District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}

CARE_NOTE = ("Educate, never pressure. Speak about the situation in neutral words and never say the viewer is "
             "in it; a loss, a debt or a court case is behind many of these searches.")
FORECLOSURE_NOTE = ("Never offer to stop or delay a foreclosure or a sale date, and never imply it. Point to a "
                    "HUD-approved housing counselor and a lawyer for every option.")
PRIVACY = [
    "Blur house numbers, street signs, mailboxes, license plates and anything readable on a document.",
    "Keep neighbors, their houses and family photos out of frame, or blur them at full size.",
    "Every real screen gets the partial blur on anything private; read the blurred frame at full size.",
    "Anyone on camera other than you gives written consent covering face, voice and first name.",
    "Captions on for Shorts and social; music only from a licence this business owns.",
]
NEEDS_A_PERSON = ["filming", "consent from anyone on camera", "every privacy check at full size",
                  "music by ear", "the title pick", "the publish go"]
HONEST = ("We are investors, so we usually offer less than a listing might bring. What you get is speed, "
          "certainty and no repairs. If listing would likely bring you more and you have the time, we will "
          "say so.")
PROCESS_STEPS = [
    ("Tell us about the house", "A short call or the form: the address, the condition and your timing."),
    ("A walkthrough and a written offer", "One visit to see the house as it is, then an offer in writing with "
                                          "how it was worked out. Getting an offer costs nothing, and you "
                                          "don't have to take it."),
    ("Closing", "A title company or closing attorney handles the papers and the money, on a date you and "
                "the buyer agree on."),
]
GENERIC_FAQ = [
    ("Do I pay anything to get an offer?", "No. Getting an offer costs nothing, and you don't have to take it."),
    ("Will my neighbors know I am selling?", "Only if you tell them. A sale to a buyer like us has no yard sign "
                                             "and no open house."),
    ("How do I know you are a real company?", "Look us up in the state's business records, read our reviews, "
                                              "and ask who handles the closing. A real buyer is glad to answer."),
    ("What if I change my mind?", "Before you sign, you can say no at any time."),
]


# ---------------------------------------------------------------------- the seller topic bank
# Each topic: what sellers ask, the outline's steps, the local facts a person fills from a named source
# (never invented here), the objections, the Shorts it yields, the b-roll, and whether a Business Profile
# post may carry it (a post may never name a private situation, so the care topics pair with a neutral
# post instead). scope says which place a video names by default: a court topic names the county.
TOPICS: list[dict] = [
    {"id": "probate", "subject": "How probate works", "scope": "county", "care": True,
     "keywords": ["probate", "executor", "personal representative", "letters testamentary", "administrator",
                  "estate attorney", "probate court"],
     "hook": "When a house is part of an estate in {place}, probate decides who can sell it. Here is how it "
             "works, step by step.",
     "promise": "who can sell an estate house, the court steps in {place}, and how the sale closes",
     "page_h1": "Selling a house through probate in {place}",
     "page_intro": "When someone dies, their house often has to go through probate before it can be sold. The "
                   "steps are not hard once you know them, and the court in {place} has its own way of doing "
                   "things. This page walks through them in plain words.",
     "steps": [
         ("Who can sell", ["Only the personal representative the court names can sign for the estate.",
                           "The court gives that person letters, and the title company will ask to see them."]),
         ("Opening the estate", ["The estate is opened with the court that handles probate for {county}.",
                                 "Bring the death certificate and the will, if there is one."]),
         ("Selling while the estate is open", ["Some sales need the court's approval and some do not. The will and "
                                               "state law decide.",
                                               "Ask the estate's attorney which rule applies before anyone signs."]),
         ("Closing the sale", ["The personal representative signs at closing.",
                               "The money goes to the estate first, then out to the heirs the way the will or the "
                               "law says."]),
     ],
     "local": [("the court that opens an estate for {county}", "the county's probate court or clerk and master web page"),
               ("how long creditors have to file a claim in {state_name}", "the state statute, or the court's own page"),
               ("when a sale needs the court's approval", "a probate attorney in {county}"),
               ("where the new deed is recorded", "the {county} Register of Deeds web page")],
     "objections": [
         ("Can the house be sold before probate is finished?",
          "Often yes, once the court names the personal representative. The estate's attorney can tell you what "
          "your court requires."),
         ("What if the family does not agree on selling?",
          "Everyone who has to sign must agree. Many families get an offer first, so there is a real number to "
          "talk about."),
         ("Does the house have to be cleaned out first?",
          "Not to sell it as-is. Take what matters to the family first, and ask the buyer what can stay."),
     ],
     "shorts": [{"hook": "Who can sell a house that is still in probate?",
                 "payoff": "Only the personal representative the court names, and the court's letters prove it."},
                {"hook": "Three papers to find before you sell an estate house",
                 "payoff": "The will, the court's letters, and the deed."},
                {"hook": "Can an estate house be sold before probate ends?",
                 "payoff": "Often yes, once the court names the personal representative."}],
     "broll": ["the county courthouse from the street (a public building, no faces up close)",
               "hands opening a folder of papers, with nothing on them readable",
               "a front porch with the house number out of frame"],
     "thumb": ["Who signs?", "Court first", "Before you sell"], "device": "a court folder with a house key on top",
     "tags": ["probate", "probate house sale", "selling a house in probate", "estate house"],
     "gbp": None, "gbp_pair": "post_belongings"},

    {"id": "inherited", "subject": "Selling an inherited house", "scope": "county", "care": True,
     "keywords": ["inherit", "inherited", "inheritance", "parents house", "parent's house", "death in the family",
                  "after a death", "left me a house", "estate house"],
     "hook": "When a house in {place} is left to the family, there are a few steps before it can be sold. Here "
             "they are, in order.",
     "promise": "how the title passes to the family, who has to sign, and what to do with the house before it sells",
     "page_h1": "Selling an inherited house in {place}",
     "page_intro": "An inherited house can be sold, but first the family has to know how the title passed and who "
                   "can sign. In {place}, that often runs through the county's court and the Register of Deeds. "
                   "Here is how it works, step by step.",
     "steps": [
         ("How the title passed", ["A will, probate, a trust, or a deed with survivor rights each pass a house a "
                                   "different way.", "The deed and the will tell you which one applies."]),
         ("Who has to sign", ["Everyone on the title has to sign the sale.",
                              "A brother or sister who lives out of town can often sign with a notary where they live."]),
         ("The house and what is in it", ["Take the papers, photos and keepsakes first.",
                                          "Ask the buyer what can stay before you rent a dumpster."]),
         ("Taxes and the sale", ["Inherited property has its own tax rules.",
                                 "A tax adviser can tell you what applies before you sell."]),
     ],
     "local": [("the court that handles estates for {county}", "the county's probate court or clerk and master web page"),
               ("where to get a copy of the deed", "the {county} Register of Deeds web page"),
               ("the property tax on the house and where it is paid", "the {county} trustee or tax collector web page"),
               ("the tax rule on inherited property (the stepped-up basis)", "the IRS page on inherited property, or a "
                                                                            "tax adviser")],
     "objections": [
         ("What if one person on the title does not want to sell?",
          "Everyone on the title has to agree to a sale. An offer in hand often helps a family decide."),
         ("Do we have to fix the house up first?",
          "No. A house can be sold as-is. Fixing it first only makes sense if the numbers work."),
         ("Can we sell from out of state?", "Yes. Most of the papers can be signed with a notary where you live."),
     ],
     "shorts": [{"hook": "If the family shares a house, everyone on the deed signs",
                 "payoff": "One person cannot sell it alone, so get everyone on the same page first."},
                {"hook": "Four ways a house passes to the family",
                 "payoff": "A will, probate, a trust, or a deed with survivor rights."},
                {"hook": "What to take out of an inherited house first",
                 "payoff": "Papers, photos and keepsakes; ask the buyer about the rest."}],
     "broll": ["boxes of keepsakes on a table, with no names or family photos readable",
               "a front porch with the house number out of frame", "a hand holding a ring of house keys"],
     "thumb": ["Who signs?", "Keys first", "Before you sell"], "device": "a ring of old house keys",
     "tags": ["inherited house", "selling an inherited house", "sell inherited property", "inherited home"],
     "gbp": None, "gbp_pair": "post_belongings"},

    {"id": "as_is", "subject": "Selling a house as-is", "scope": "city", "care": False,
     "keywords": ["as is", "as-is", "repairs", "fixer", "bad condition", "needs work", "foundation", "roof",
                  "mold", "fire damage", "water damage", "hoarder", "old house", "condition"],
     "hook": "Here is what selling a house as-is in {place} really means, and which repairs are worth skipping.",
     "promise": "what as-is means, which repairs are worth doing, and how a buyer prices the rest",
     "page_h1": "Selling a house as-is in {place}",
     "page_intro": "Selling as-is means you sell the house the way it is today, with no repairs and no cleaning. "
                   "Here is how it works in {place}, and what you still have to tell a buyer.",
     "steps": [
         ("What as-is means", ["You sell the house the way it is, with no repairs.",
                               "You still tell the buyer about problems you know of."]),
         ("Repairs worth doing", ["Small things that help a listing can pay off.",
                                  "Big jobs like a roof or a foundation rarely pay you back before a sale."]),
         ("How a buyer prices repairs", ["A buyer looks at what the house would sell for fixed up.",
                                         "Then they take out the repairs and their costs, and that is the offer."]),
         ("The walkthrough", ["A buyer walks the house once to see the condition.",
                              "No need to clean or stage; they are looking at the bones."]),
     ],
     "local": [("what a seller must disclose in {state_name}", "the state's seller disclosure law or form"),
               ("common repairs in older houses in {place}", "your own walkthroughs, or a local inspector"),
               ("whether {place} asks for an inspection or a certificate before a sale",
                "the city or county codes office web page")],
     "objections": [
         ("Will an as-is offer be very low?",
          "It will be less than a fixed-up house would bring, because the buyer pays for the repairs. Ask how the "
          "offer was worked out."),
         ("Do I need to clean out the house?", "Not for an as-is sale. Take what you want and ask the buyer what "
                                               "can stay."),
         ("What if the house has a problem I do not know about?",
          "You only have to share what you know. The walkthrough is the buyer's chance to look."),
     ],
     "shorts": [{"hook": "Which repairs are worth doing before you sell a house?",
                 "payoff": "Small fixes can help a listing; big jobs rarely pay you back."},
                {"hook": "What does selling a house as-is really mean?",
                 "payoff": "No repairs, but you still share the problems you know about."},
                {"hook": "How a buyer turns repairs into an offer, in three steps",
                 "payoff": "The fixed-up value, minus the repairs, minus their costs."}],
     "broll": ["a worn porch or roof line, with the house number out of frame", "a toolbox on a wood floor",
               "an empty room in daylight"],
     "thumb": ["Skip repairs?", "Sell it as-is", "Before you fix"], "device": "a toolbox with one loose shingle",
     "tags": ["sell house as is", "selling a house as is", "sell house that needs repairs", "fixer upper"],
     "gbp": "post_as_is", "gbp_pair": "post_as_is"},

    {"id": "cash_offer", "subject": "How a cash offer is worked out", "scope": "city", "care": False,
     "keywords": ["cash offer", "how much", "worth", "value", "estimate", "cash buyer", "cash for houses",
                  "we buy houses", "cash home buyer", "cash home buyers", "buy my house", "sell house for cash"],
     "hook": "Here is how a cash buyer in {place} works out an offer on a house, line by line.",
     "promise": "the three numbers behind a cash offer, and why it is usually less than a listing might bring",
     "page_h1": "How a cash offer on a house is worked out in {place}",
     "page_intro": "A cash offer is not a guess. It starts with what the house would sell for once fixed up, then "
                   "takes out the repairs and the buyer's costs. Here is how that math works in {place}.",
     "steps": [
         ("What the house would sell for fixed up", ["A buyer looks at recent sales of similar houses nearby.",
                                                     "Fixed-up sales set the top of the range."]),
         ("What the repairs cost", ["The walkthrough shows what needs work.",
                                    "The buyer prices the roof, the kitchen, the floors and the rest."]),
         ("The buyer's costs", ["Holding the house, closing twice, and the work of reselling it.",
                                "These costs are real, and an honest buyer will name them."]),
         ("What is left is the offer", ["That is why a cash offer is usually less than a listing might bring.",
                                        "What you get in return is speed, certainty and no repairs."]),
     ],
     "local": [("recent sales of similar houses near the house", "public sale records or a local agent's report, "
                                                                 "with the dates"),
               ("what common repairs cost in {place}", "quotes from local contractors"),
               ("the buyer's own costs to hold and resell", "the buyer's own numbers, shown to you")],
     "objections": [
         ("Why is a cash offer less than a listing?",
          "The buyer pays for the repairs, the holding costs and the resale. You get speed and no repairs in return."),
         ("Can I ask how you got the number?", "Yes. A good buyer will walk you through it."),
         ("Do I have to take the offer?", "No. Getting an offer costs nothing, and you don't have to take it."),
     ],
     "shorts": [{"hook": "How a cash offer is worked out in three numbers",
                 "payoff": "The fixed-up value, minus repairs, minus the buyer's costs."},
                {"hook": "Why is a cash offer less than a listing price?",
                 "payoff": "The buyer pays for repairs, holding and resale; you get speed."},
                {"hook": "Ask every cash buyer this one question",
                 "payoff": "How did you get the number? A good buyer will show you."}],
     "broll": ["a hand writing on a notepad, with nothing readable", "a walk past houses on a street, numbers out "
               "of frame", "a kitchen that needs work"],
     "thumb": ["Three numbers", "The math", "How it works"], "device": "a notepad with three short lines",
     "tags": ["cash offer for my house", "how cash offers work", "cash home buyers", "we buy houses"],
     "gbp": "post_cash_offer", "gbp_pair": "post_cash_offer"},

    {"id": "timeline", "subject": "How long a house sale takes", "scope": "city", "care": False,
     "keywords": ["how long", "fast", "quick", "quickly", "timeline", "asap", "days", "how soon", "speed"],
     "hook": "Here is how long it takes to sell a house in {place}, from the first call to closing, and what "
             "slows it down.",
     "promise": "how long a listing takes, how long a cash sale takes, and what can slow either one down",
     "page_h1": "How long it takes to sell a house in {place}",
     "page_intro": "How long a sale takes depends on how you sell. Here is the usual path in {place} for a listing "
                   "and for a cash sale, and the things that slow both down.",
     "steps": [
         ("Listing with an agent", ["Getting the house ready, showings, offers, then the buyer's loan.",
                                    "The loan and the appraisal take the most time."]),
         ("Selling for cash", ["A walkthrough, a written offer, then the title work.",
                               "With no loan to wait on, closing depends on the title work."]),
         ("What slows a sale down", ["Title problems, an open estate, or a lien.",
                                     "Each one can be fixed, but it adds time."]),
         ("Picking your closing date", ["A cash sale can often close when you are ready.",
                                        "Ask the buyer to put the date in the contract."]),
     ],
     "local": [("how many days houses in {place} sit on the market", "a real source such as the local Realtor "
                                                                   "association report, with its date"),
               ("how long title work takes at local title companies", "a title company you trust"),
               ("our usual days from offer to closing", "your own closed deals (only what is true for us)")],
     "objections": [
         ("Can a sale close in less than a month?",
          "A cash sale often can, when the title is clear. Ask the buyer what they need."),
         ("What if I need more time to move?", "Ask for a later closing date, or time to stay after closing, in "
                                               "writing."),
         ("Why would a sale take longer than promised?",
          "Usually title problems. A buyer should tell you early if they find one."),
     ],
     "shorts": [{"hook": "What slows down a house sale the most?",
                 "payoff": "The buyer's loan in a listing, and title problems in any sale."},
                {"hook": "How long a cash sale takes, step by step",
                 "payoff": "A walkthrough, a written offer, the title work, then closing."},
                {"hook": "If you need more time to move, ask for this",
                 "payoff": "A later closing date, or time to stay after closing, in writing."}],
     "broll": ["a wall calendar with no names on it", "moving boxes in a hallway",
               "a car pulling into a driveway, with the plate out of frame"],
     "thumb": ["How long?", "First call to close", "The timeline"], "device": "a wall calendar with one circled day",
     "tags": ["how long to sell a house", "sell house fast", "how fast can i sell my house", "quick house sale"],
     "gbp": "post_timeline", "gbp_pair": "post_timeline"},

    {"id": "sell_vs_list", "subject": "Cash buyer or listing with an agent", "scope": "city", "care": False,
     "keywords": ["realtor", "agent", "listing", "list my house", "without a realtor", "commission", "versus", " vs "],
     "hook": "Here is an honest look at selling a house in {place} to a cash buyer, or listing it with an agent.",
     "promise": "when listing makes more sense, when a cash sale does, and how to compare two offers fairly",
     "page_h1": "Selling to a cash buyer or listing with an agent in {place}",
     "page_intro": "Both ways of selling work, for different people. Here is an honest comparison for {place}: when "
                   "a listing likely brings more money, and when speed, certainty and no repairs matter more.",
     "steps": [
         ("When listing makes more sense", ["The house is in good shape and you have time.",
                                            "A good agent can often get more money on the open market."]),
         ("When a cash sale makes sense", ["The house needs work, or you need a sure date.",
                                           "No repairs, no showings, and no waiting on a buyer's loan."]),
         ("Comparing two offers fairly", ["Look at what you keep after costs, not just the price.",
                                          "Count commissions, repairs, months of holding, and the chance a deal "
                                          "falls through."]),
         ("Asking the right questions", ["Ask any buyer how they reached the number.",
                                         "Ask any agent for recent sales like yours."]),
     ],
     "local": [("how long houses in {place} sit on the market", "a local Realtor association report, with its date"),
               ("what agents in the area usually charge", "a few local agents, asked directly"),
               ("recent sales of houses like yours", "public sale records or an agent's report")],
     "objections": [
         ("Will you tell me if listing is better for me?",
          "Yes. If a listing would likely bring you more and you have the time, we will say so."),
         ("Is a cash offer always lower?",
          "It is usually less than a listing might bring. In return you get speed and certainty."),
         ("Can I talk to an agent and a buyer at the same time?",
          "Yes. Getting both numbers is the best way to decide."),
     ],
     "shorts": [{"hook": "When should you list a house instead of selling for cash?",
                 "payoff": "When it is in good shape and you have time to wait."},
                {"hook": "How to compare a cash offer and a listing fairly",
                 "payoff": "Compare what you keep after costs, not the price."},
                {"hook": "Get both numbers before you decide how to sell",
                 "payoff": "An agent's estimate and a cash offer, side by side."}],
     "broll": ["two printed offers on a table, with nothing readable", "a handshake from the side",
               "a street of houses with the numbers out of frame"],
     "thumb": ["List or sell?", "Both numbers", "Honest answer"], "device": "two envelopes side by side",
     "tags": ["sell to cash buyer or realtor", "cash buyer vs realtor", "sell house without realtor",
              "cash offer vs listing"],
     "gbp": "post_compare", "gbp_pair": "post_compare"},

    {"id": "tenants", "subject": "Selling a rental house with tenants", "scope": "city", "care": False,
     "keywords": ["tenant", "tenants", "rental", "landlord", "renters", "lease", "investment property"],
     "hook": "A rental house in {place} can be sold with the tenants still living in it. Here is how that works.",
     "promise": "what happens to the lease, how to handle the walkthrough, and who keeps the deposit",
     "page_h1": "Selling a rental house with tenants in {place}",
     "page_intro": "Selling a rental with tenants in place is common, and the lease does not end just because the "
                   "house sells. Here is how a sale works in {place} when someone still lives there.",
     "steps": [
         ("Read the lease first", ["A sale does not end a lease. The new owner takes it over.",
                                   "Check what notice the lease asks for before anyone visits."]),
         ("The walkthrough", ["Give the tenants the notice the lease and the law ask for.",
                              "Pick a time that works for them; a calm tenant makes for a smooth sale."]),
         ("Deposits and rent", ["Security deposits move to the buyer at closing.",
                                "Rent for the month of closing is split by the day."]),
         ("Who buys rentals with tenants", ["Many cash buyers keep the tenants and the lease.",
                                            "That means no empty months while you wait to sell."]),
     ],
     "local": [("how much notice {state_name} law asks a landlord to give before entering",
                "the state landlord and tenant law, or a local landlord attorney"),
               ("how security deposits move to a new owner in {state_name}", "the state landlord and tenant law"),
               ("the property tax on the house and where it is paid", "the county trustee or tax collector web page")],
     "objections": [
         ("Do the tenants have to move out before I sell?", "No. A house can be sold with the lease in place."),
         ("What if the tenants owe back rent?",
          "Tell the buyer up front. A buyer can price that in, and a lawyer can tell you your options."),
         ("Will the tenants know who you are?",
          "Only what you choose to tell them. The walkthrough can be short and respectful."),
     ],
     "shorts": [{"hook": "Can you sell a rental house with tenants in it?",
                 "payoff": "Yes; the lease stays in place and moves to the new owner."},
                {"hook": "Who keeps the security deposit when a rental sells?",
                 "payoff": "It moves to the buyer at closing."},
                {"hook": "How to set up a walkthrough with tenants at home",
                 "payoff": "Give the notice the lease asks for and pick a time that suits them."}],
     "broll": ["a front door with the house number out of frame", "a lease folder on a table, with nothing readable",
               "keys on a ring"],
     "thumb": ["Tenants stay?", "Sell the rental", "The lease"], "device": "a lease folder and a single key",
     "tags": ["sell rental property", "selling a house with tenants", "sell rental house", "landlord selling house"],
     "gbp": "post_tenants", "gbp_pair": "post_tenants"},

    {"id": "closing_costs", "subject": "Closing costs when you sell a house", "scope": "city", "care": False,
     "keywords": ["closing cost", "closing costs", "fees to sell", "who pays", "transfer tax", "title fees",
                  "seller fees"],
     "hook": "Here are the closing costs a seller in {place} usually pays, and the ones a cash buyer may cover.",
     "promise": "what closing costs are, who usually pays what in {state_name}, and how to read the settlement statement",
     "page_h1": "Closing costs when you sell a house in {place}",
     "page_intro": "Closing costs are the fees paid on the day a house changes hands. Here is what they usually are "
                   "in {place}, who pays which ones, and how to read the statement you sign.",
     "steps": [
         ("What closing costs are", ["Title work, recording fees and the state's transfer tax are the usual ones.",
                                     "Agent commissions are separate, and only when there is an agent."]),
         ("Who pays what", ["Custom and the contract decide who pays each cost.",
                            "The contract is the final word, so read it."]),
         ("What a cash buyer may cover", ["Some cash buyers pay the closing costs; ask before you sign.",
                                          "Get it in the contract, not just on the phone."]),
         ("Reading the settlement statement", ["The title company sends a statement before closing.",
                                               "Read every line and ask about anything you do not understand."]),
     ],
     "local": [("the transfer tax on a sale in {state_name}", "the state revenue department or the county Register "
                                                               "of Deeds page"),
               ("the recording fee for a deed in the county", "the county Register of Deeds web page"),
               ("which closing costs this company pays", "your own contract (only what is true for us)")],
     "objections": [
         ("Do I pay anything to get an offer?", "No. Getting an offer costs nothing, and you don't have to take it."),
         ("Are there fees taken out of what I get at closing?", "Only what the settlement statement lists. Read it "
                                                                "before closing."),
         ("Why do closing costs differ from house to house?",
          "They depend on the price, the county, and what the contract says."),
     ],
     "shorts": [{"hook": "Who pays closing costs when you sell a house?",
                 "payoff": "The contract decides, so read it line by line before you sign."},
                {"hook": "Three closing costs every seller should ask about",
                 "payoff": "Title work, recording fees, and the transfer tax."},
                {"hook": "How to read your settlement statement before closing",
                 "payoff": "Every line has a name; ask about any you do not know."}],
     "broll": ["a pen on a closing folder, with nothing readable", "a calculator on a desk", "a handshake from the side"],
     "thumb": ["Who pays?", "Read this first", "Closing day"], "device": "a closing folder and a pen",
     "tags": ["closing costs", "seller closing costs", "who pays closing costs", "closing costs for sellers"],
     "gbp": "post_closing_costs", "gbp_pair": "post_closing_costs"},

    {"id": "process", "subject": "What happens after you ask for an offer", "scope": "city", "care": False,
     "keywords": ["how it works", "what happens", "walkthrough", "process", "steps", "how does it work"],
     "hook": "Here is what happens after you ask a home buyer in {place} for an offer, from the first call to closing.",
     "promise": "each step from the first call to closing, and what you decide at each one",
     "page_h1": "What happens after you ask for an offer in {place}",
     "page_intro": "Asking for an offer should not feel like a trap. Here is each step from the first call to closing "
                   "in {place}, and where you are free to say no.",
     "steps": [
         ("A short call", ["A few questions about the house and your timing.",
                           "No pressure, and no need to have anything ready."]),
         ("A walkthrough", ["One visit to see the house as it is.", "No cleaning or repairs needed first."]),
         ("A written offer", ["The offer comes in writing, with how it was worked out.",
                              "Take your time; getting an offer costs nothing, and you don't have to take it."]),
         ("Closing", ["A title company handles the papers and the money.",
                      "You and the buyer agree on a date that works for you."]),
     ],
     "local": [("the title companies that handle closings in {place}", "the title companies' own pages"),
               ("our usual days from offer to closing", "your own closed deals (only what is true for us)"),
               ("what the walkthrough looks at in older houses in {place}", "your own walkthroughs")],
     "objections": [
         ("Do I have to be there for the walkthrough?", "Someone needs to let the buyer in. Ask how long it takes."),
         ("What if I change my mind?", "Before you sign, you can say no at any time."),
         ("Is the offer in writing?", "It should be. Never accept an offer that is only spoken."),
     ],
     "shorts": [{"hook": "What happens after you ask a buyer for an offer?",
                 "payoff": "A short call, a walkthrough, a written offer, then closing."},
                {"hook": "You can say no at every step until you sign",
                 "payoff": "Getting an offer costs nothing, and you don't have to take it."},
                {"hook": "Why every offer should come to you in writing",
                 "payoff": "A written offer shows how the number was worked out."}],
     "broll": ["a phone call from the side", "a walk up to a front door with the number out of frame",
               "a pen signing, with nothing readable"],
     "thumb": ["What happens next", "No surprises", "Step by step"], "device": "a phone and a front door key",
     "tags": ["how selling to a cash buyer works", "cash home buyer process", "what happens when you sell for cash",
              "sell house for cash steps"],
     "gbp": "post_process", "gbp_pair": "post_process"},

    {"id": "liens", "subject": "Selling a house with a lien", "scope": "county", "care": True,
     "keywords": ["lien", "liens", "back taxes", "property taxes", "property tax", "judgment", "code violation",
                  "unpaid taxes", "tax"],
     "hook": "A house in {place} with back taxes or a lien on it can still be sold. Here is how the money gets "
             "sorted out at closing.",
     "promise": "how to find out what is owed, how liens are paid at closing, and what to do if more is owed than "
                "the house is worth",
     "page_h1": "Selling a house with a lien or back taxes in {place}",
     "page_intro": "A lien or unpaid property tax does not have to block a sale. Most of the time it is paid off at "
                   "closing, out of the sale. Here is how that works in {place}.",
     "steps": [
         ("Find out what is owed", ["A title search lists the liens and any unpaid taxes.",
                                    "The county shows the property tax owed and for which years."]),
         ("How liens are paid", ["Most liens are paid at closing, out of the sale money.",
                                 "The title company sends each payoff and gets a release."]),
         ("When more is owed than the house is worth", ["Talk to the lien holder; some take less than the full amount.",
                                                        "A lawyer can tell you every option before you sign."]),
         ("Judgments and code liens", ["These are paid or settled the same way at closing.",
                                       "Ask the county or the city for an exact payoff letter."]),
     ],
     "local": [("where to see the property tax owed on a house in {county}", "the {county} trustee or tax collector "
                                                                          "web page"),
               ("where liens and judgments are recorded", "the {county} Register of Deeds web page"),
               ("who to ask about a city code lien", "the city or county codes office web page")],
     "objections": [
         ("Can I sell if I owe back property taxes?", "Yes. The taxes are usually paid from the sale at closing."),
         ("Will the lien come out of what I get?", "Yes, at closing, before you are paid. The settlement statement "
                                                  "shows each payoff."),
         ("What if a lien is a mistake?", "Ask the lien holder for proof, and ask the title company to help clear it."),
     ],
     "shorts": [{"hook": "Can you sell a house with a lien on it?",
                 "payoff": "Yes; the lien is usually paid from the sale at closing."},
                {"hook": "How to find every lien on a house before you sell",
                 "payoff": "A title search, plus the county's property tax page."},
                {"hook": "What a payoff letter is and why you need one",
                 "payoff": "It is the exact amount owed, so closing can pay it off."}],
     "broll": ["the county building from the street (a public building)", "a folder of papers with nothing readable",
               "a pen beside a closing statement with nothing readable"],
     "thumb": ["Still sellable", "Paid at closing", "Before you sell"], "device": "a title folder with a paper clip",
     "tags": ["sell house with lien", "selling a house with back taxes", "property tax lien", "sell house with judgment"],
     "gbp": None, "gbp_pair": "post_closing_costs"},

    {"id": "relocation", "subject": "Selling your house before a move", "scope": "city", "care": False,
     "keywords": ["moving", "relocat", "out of state", "job transfer", "military", "pcs", "move away", "sell remotely"],
     "hook": "Here is how to sell a house in {place} before a move, or after you have already left.",
     "promise": "how to time the sale with the move, how to close from out of town, and what to do with things left "
                "behind",
     "page_h1": "Selling your house in {place} before a move",
     "page_intro": "A move puts a clock on a sale. Here is how to sell a house in {place} on your schedule, including "
                   "closing from out of town.",
     "steps": [
         ("Timing the sale and the move", ["Pick the order first: sell then move, or move then sell.",
                                           "A cash sale can often close on a date you choose."]),
         ("Closing from out of town", ["Most papers can be signed with a mobile notary where you are.",
                                       "The money can be wired to your bank."]),
         ("Things left in the house", ["Take what you want, then sell or give away what you can.",
                                       "Ask the buyer what can stay."]),
         ("Keeping the house safe while it is empty", ["Tell your insurance company the house is empty.",
                                                       "Ask a neighbor to keep an eye on it."]),
     ],
     "local": [("how a mobile notary or remote closing works in {state_name}", "a local title company"),
               ("where to donate furniture and household goods in {place}", "the donation centers' own pages"),
               ("how to stop or move the utilities in {place}", "the local utility companies' pages")],
     "objections": [
         ("Do I have to come back to close?", "Usually not. A mobile notary can meet you where you live."),
         ("What if the house does not sell before I move?", "A cash sale can happen after you move, with the house "
                                                            "empty or not."),
         ("Can I leave furniture behind?", "Ask the buyer. Some take the house with things in it."),
     ],
     "shorts": [{"hook": "Can you sell a house without coming back to close?",
                 "payoff": "Usually yes, with a mobile notary where you live."},
                {"hook": "Sell first or move first, and how to decide",
                 "payoff": "Pick the order, then pick a buyer who fits that date."},
                {"hook": "Before you leave an empty house, do these two things",
                 "payoff": "Call your insurer, and ask a neighbor to watch it."}],
     "broll": ["moving boxes in a hallway", "a car loaded for a trip, with the plate out of frame", "a key handed over"],
     "thumb": ["Moving soon?", "Sell from afar", "Before you go"], "device": "a moving box with a house key on it",
     "tags": ["sell house before moving", "sell house moving out of state", "relocation home sale", "sell house remotely"],
     "gbp": "post_move", "gbp_pair": "post_move"},

    {"id": "scams", "subject": "How to check a home buyer is real", "scope": "city", "care": False,
     "keywords": ["scam", "legit", "legitimate", "reviews", "trust", "bbb", "real company", "is it safe"],
     "hook": "Here are four checks to tell a real home buyer in {place} from a scam, before you sign anything.",
     "promise": "four quick checks that tell you whether a buyer is real",
     "page_h1": "How to check a home buyer in {place} is real",
     "page_intro": "Most home buyers are honest, but some are not. Here are four checks anyone in {place} can run "
                   "before signing with a buyer.",
     "steps": [
         ("Look up the company", ["Search the state's business records for the company name.",
                                  "A real company is registered and in good standing."]),
         ("Read the reviews", ["Read the company's Google reviews, the good and the bad.",
                               "Look for reviews from real people in nearby towns."]),
         ("Never pay a fee", ["A real buyer does not charge you to make an offer.",
                              "Walk away from anyone who asks for money up front."]),
         ("A title company holds the money", ["The money moves through a title company or a closing attorney.",
                                              "Never wire money to a buyer directly."]),
     ],
     "local": [("where to look up a company in {state_name}", "the Secretary of State's business search page"),
               ("title companies people use in {place}", "the title companies' own pages"),
               ("where to report a scam in {state_name}", "the state attorney general's consumer page")],
     "objections": [
         ("Why do so many companies want to buy houses?",
          "Buying houses is a business. A real buyer will tell you plainly how they make money."),
         ("Can I check you out?", "Please do. Look us up with the state, read our reviews, and ask who handles the "
                                  "closing."),
         ("What if a buyer backs out?", "Ask what happens if they do, and get it in writing in the contract."),
     ],
     "shorts": [{"hook": "Four checks before you sell to a cash buyer",
                 "payoff": "State records, reviews, no fees, and a title company."},
                {"hook": "Never pay a fee to get an offer on your house",
                 "payoff": "A real buyer does not charge you to make an offer."},
                {"hook": "Who should hold the money when you sell a house?",
                 "payoff": "A title company or a closing attorney, never the buyer."}],
     "broll": ["a laptop showing the state's business search page (a real page, nothing private)",
               "a phone showing reviews, with names blurred", "a handshake from the side"],
     "thumb": ["Real or not?", "Four checks", "Check first"], "device": "a magnifying glass over a business card",
     "tags": ["is we buy houses legit", "cash home buyer scams", "how to check a home buyer", "legit cash home buyers"],
     "gbp": "post_scams", "gbp_pair": "post_scams"},

    {"id": "divorce", "subject": "Selling a house during a divorce", "scope": "county", "care": True,
     "keywords": ["divorce", "separation", "separating", "marital home", "splitting up"],
     "hook": "Here is how a house gets sold in {place} when a marriage is ending, and who has to sign.",
     "promise": "who has to sign, how the sale fits the court's orders, and how the money is split at closing",
     "page_h1": "Selling a house during a divorce in {place}",
     "page_intro": "Selling a shared house while a marriage ends takes care and clear paperwork. Here is how a sale "
                   "works in {place}, who signs, and how the money is handled at closing.",
     "steps": [
         ("Who has to sign", ["Everyone on the deed signs the sale.",
                              "The deed at the Register of Deeds shows whose names are on it."]),
         ("The court's orders", ["A court may set rules about the house while the case is open.",
                                 "Each side's lawyer should see the offer before anyone signs."]),
         ("Splitting the money", ["The title company pays out the money the way the written agreement says.",
                                  "Nobody has to hand money to the other person directly."]),
         ("Keeping it calm", ["Each person can sign at a different time and place.",
                              "A buyer who works with both lawyers keeps things simple."]),
     ],
     "local": [("the court that handles divorce cases for {county}", "the county's circuit or chancery court web page"),
               ("where to get a copy of the deed", "the {county} Register of Deeds web page"),
               ("how {state_name} treats a house owned by both spouses", "a family law attorney in {county}")],
     "objections": [
         ("Do we both have to agree to sell?", "Both people on the deed have to sign. The lawyers can help you get "
                                               "there."),
         ("Do we have to be in the same room to sign?", "No. Each person can sign separately, often with a notary."),
         ("Who gets the money?", "The title company pays it out the way your written agreement or the court order "
                                 "says."),
     ],
     "shorts": [{"hook": "Do both people have to sign to sell the house?",
                 "payoff": "Everyone on the deed signs; the lawyers help you agree."},
                {"hook": "You do not have to be in one room to sign",
                 "payoff": "Each person can sign separately, often with a notary."},
                {"hook": "Who hands out the money when a shared house sells?",
                 "payoff": "The title company, following the written agreement."}],
     "broll": ["two pens on a table, with no papers readable", "a front door with the house number out of frame",
               "keys set on a counter"],
     "thumb": ["Who signs?", "Sign separately", "Fair and simple"], "device": "two pens and one house key",
     "tags": ["selling a house during divorce", "sell house divorce", "divorce house sale", "selling marital home"],
     "gbp": None, "gbp_pair": "post_process"},

    {"id": "foreclosure", "subject": "How foreclosure works", "scope": "county", "care": True,
     "keywords": ["foreclos", "behind on", "missed payments", "trustee sale", "auction", "pre foreclosure",
                  "notice of default"],
     "hook": "Here is how foreclosure works in {place}, step by step, so you know the timeline and where to get "
             "real advice.",
     "promise": "what starts a foreclosure in {state_name}, where the sale is posted, the choices people have before "
                "the sale, and who gives free advice",
     "page_h1": "How foreclosure works in {place}",
     "page_intro": "Foreclosure has a set order in {state_name}, and knowing it helps. This page explains the steps, "
                   "where the sale is posted for {place}, and where to get free advice. We are a home buyer, not a "
                   "lender or a lawyer, and we never promise anything about a sale date.",
     "steps": [
         ("What starts it", ["After missed payments, the lender sends the notices the law requires.",
                             "In {state_name}, the steps and the timing are set by state law."]),
         ("Where the sale is posted", ["The sale is published in a public notice before it happens.",
                                       "The trustee named in the notice runs the sale."]),
         ("The choices before the sale", ["Talk to the lender, a HUD-approved housing counselor, or a lawyer.",
                                          "Selling the house can pay off the loan when there is equity, but only a "
                                          "lawyer can tell you every option."]),
         ("What happens at and after the sale", ["The house goes to the highest bidder at the trustee sale.",
                                                 "Ask a lawyer what rights remain after the sale in {state_name}."]),
     ],
     "local": [("the notice steps and timing for a foreclosure in {state_name}", "the state statute, or a lawyer"),
               ("where foreclosure sale notices are published for {county}", "the county's legal notice newspaper or "
                                                                            "the state public notice site"),
               ("a HUD-approved housing counselor near {place}", "HUD's housing counselor search page"),
               ("free legal help in the area", "the local legal aid office's page")],
     "objections": [
         ("Can a home buyer do anything about the sale date?",
          "We are a home buyer, not a lawyer, so we never promise anything about a sale date. A housing counselor "
          "or a lawyer can tell you every option."),
         ("Is there still time to sell?", "It depends on the timing and the equity. A lawyer can tell you where "
                                          "things stand."),
         ("Who gives free advice?", "A HUD-approved housing counselor gives free advice, and legal aid may help with "
                                    "the law."),
     ],
     "shorts": [{"hook": "Who gives free advice about a foreclosure near you?",
                 "payoff": "A HUD-approved housing counselor, and legal aid for the law."},
                {"hook": "How a foreclosure works in four plain steps",
                 "payoff": "Notices, a published sale, the trustee sale, then what rights remain."},
                {"hook": "Where is a foreclosure sale posted, and who runs it?",
                 "payoff": "In a public notice, run by the trustee the notice names."}],
     "broll": ["the county courthouse from the street (a public building)",
               "a newspaper legal notice page, blurred so no names show", "a calendar with no names on it"],
     "thumb": ["Know the steps", "Free advice", "The timeline"], "device": "a folded newspaper notice page",
     "tags": ["foreclosure process", "how foreclosure works", "foreclosure timeline", "trustee sale"],
     "gbp": None, "gbp_pair": "post_scams"},

    {"id": "belongings", "subject": "What to do with things left in a house", "scope": "city", "care": False,
     "keywords": ["clean out", "cleanout", "junk", "belongings", "furniture", "stuff left", "contents",
                  "things left"],
     "hook": "Here is what to do with the furniture and everything else left in a house in {place} before it sells.",
     "promise": "what to take first, where to donate or sell the rest, and what a buyer may let you leave",
     "page_h1": "What to do with things left in a house in {place}",
     "page_intro": "A full house is one of the hardest parts of selling. Here is how to sort it in {place}: what to "
                   "keep, what to donate, and what to ask the buyer about.",
     "steps": [
         ("Take what matters first", ["Papers, photos, keepsakes, and anything with a name on it.",
                                      "Do this before anyone else comes through."]),
         ("Donate or sell what you can", ["Local donation centers pick up furniture.",
                                          "Neighbors and family may want some of it."]),
         ("Ask the buyer what can stay", ["Some buyers take the house with things in it.",
                                          "Get it in writing so nobody is surprised."]),
         ("The last sweep", ["Check the closets, the attic, and the garage.",
                             "Leave the keys and the garage remotes."]),
     ],
     "local": [("donation centers that pick up furniture in {place}", "the donation centers' own pages"),
               ("bulky trash pickup rules in {place}", "the city or county solid waste page"),
               ("whether this company takes houses with things in them", "your own contract (only what is true for us)")],
     "objections": [
         ("Do I have to empty the house before selling?", "Not if the buyer agrees to take it with things in it. Ask "
                                                          "first."),
         ("What about papers with personal information?", "Take them, or shred them. Never leave them for anyone."),
         ("How long does a cleanout take?", "It depends on the house. Start with what matters most."),
     ],
     "shorts": [{"hook": "What to take out of a house before you sell it",
                 "payoff": "Papers, photos and anything with a name on it."},
                {"hook": "Do you have to empty a house before selling?",
                 "payoff": "Not always; ask the buyer what can stay, in writing."},
                {"hook": "Check these three places before you hand over the keys",
                 "payoff": "The closets, the attic, and the garage."}],
     "broll": ["boxes and furniture in a room, with no family photos readable",
               "a donation truck from the street, with the plate out of frame", "an empty closet"],
     "thumb": ["What stays?", "Clear it out", "Keep or leave"], "device": "a moving box with a lamp sticking out",
     "tags": ["house cleanout before selling", "what to do with furniture when selling house", "sell house with contents",
              "house cleanout"],
     "gbp": "post_belongings", "gbp_pair": "post_belongings"},
]
BY_ID = {t["id"]: t for t in TOPICS}
# The order videos are planned when nothing in Search Console says otherwise: the most asked first, the
# care topics spaced out so a month never reads as a run of hard news.
ORDER = ["probate", "as_is", "cash_offer", "inherited", "timeline", "sell_vs_list", "tenants", "closing_costs",
         "liens", "process", "relocation", "scams", "divorce", "foreclosure", "belongings"]

# Business Profile post topics. A post is public and Google rejects a phone or a link in its text; the
# seller rules forbid naming a private situation, a price or a seller's address there. Every topic here
# passes compliance.check(..., "gbp_post"), pinned by a test.
POSTS: list[dict] = [
    {"id": "post_process", "topic": "What happens after you ask for an offer",
     "angle": "The steps from the first call to closing in plain words, and where the seller can say no.", "cta": "LEARN_MORE"},
    {"id": "post_cash_offer", "topic": "How a cash offer is worked out",
     "angle": "The three numbers behind every cash offer, shown simply, and why it is usually less than a listing "
              "might bring.", "cta": "LEARN_MORE"},
    {"id": "post_closing_costs", "topic": "Who pays closing costs",
     "angle": "The usual closing costs, who pays each one, and how to read the settlement statement.", "cta": "LEARN_MORE"},
    {"id": "post_timeline", "topic": "How long a sale takes",
     "angle": "The usual path from the first call to closing for a listing and for a cash sale, and what slows each "
              "down.", "cta": "CALL"},
    {"id": "post_as_is", "topic": "Selling a house that needs repairs",
     "angle": "What selling as-is means, and which repairs are not worth doing before a sale.", "cta": "CALL"},
    {"id": "post_tenants", "topic": "Selling a rental with tenants in place",
     "angle": "A lease stays in force after a sale; here is how a sale with tenants works.", "cta": "LEARN_MORE"},
    {"id": "post_move", "topic": "Selling before a move",
     "angle": "How to sell from out of town, including closing with a mobile notary.", "cta": "CALL"},
    {"id": "post_belongings", "topic": "What to do with things left in a house",
     "angle": "Take what matters first, donate what you can, and ask the buyer what can stay.", "cta": "LEARN_MORE"},
    {"id": "post_scams", "topic": "How to check a home buyer is real",
     "angle": "Four checks: the state business search, reviews, never paying a fee, and a title company holding the "
              "money.", "cta": "LEARN_MORE"},
    {"id": "post_compare", "topic": "Cash buyer or an agent: an honest comparison",
     "angle": "When listing makes more sense, and when a cash sale does.", "cta": "LEARN_MORE"},
    {"id": "post_walkthrough", "topic": "What to expect at a walkthrough",
     "angle": "One visit, no cleaning first, and what a buyer looks at in an older house.", "cta": "LEARN_MORE"},
    {"id": "post_area", "topic": "We buy houses in {place}",
     "angle": "Who we are, the towns we buy in, and how to reach us with the call button.", "cta": "CALL"},
]
POST_BY_ID = {p["id"]: p for p in POSTS}


# ---------------------------------------------------------------------- small helpers
def next_monday(d: date) -> date:
    """The Monday after d (a week that has not started yet; on a Monday, the next one)."""
    return d + timedelta(days=(7 - d.weekday()) % 7 or 7)


def _day(d: date) -> str:
    return "%s %s %d" % (d.strftime("%a"), d.strftime("%b"), d.day)


def _clean(text: str) -> str:
    return textrules.clean(" ".join(str(text or "").split()))


class _Vars(dict):
    """format_map that leaves a placeholder it does not know as written."""

    def __missing__(self, key: str) -> str:
        return "{%s}" % key


def _fill(text: str, v: dict) -> str:
    return str(text or "").format_map(_Vars(v))


def state_name(abbr: str) -> str:
    a = str(abbr or "").strip()
    return STATES.get(a.upper(), a)


def places_of(profile: dict) -> dict:
    """The service area as display names: counties with 'County', cities, neighborhoods, the state, and the
    base city (where the business is based)."""
    area = profile.get("service_area") or {}
    b = profile.get("business") or {}
    counties = []
    for c in area.get("counties") or []:
        c = str(c or "").strip()
        if c:
            counties.append(c if c.lower().endswith("county") else "%s County" % c)
    cities = [str(c).strip() for c in area.get("cities") or [] if str(c or "").strip()]
    hoods = [str(c).strip() for c in area.get("neighborhoods") or [] if str(c or "").strip()]
    st = str(area.get("state") or (b.get("address") or {}).get("state") or "").strip()
    base = str((b.get("address") or {}).get("city") or (cities[0] if cities else "")).strip()
    return {"counties": counties, "cities": cities, "neighborhoods": hoods, "state": st,
            "state_name": state_name(st), "base_city": base}


def _match_names(pl: dict) -> list[tuple[str, str]]:
    """(lowercase text to find, display name), longest first, so 'knox county' wins over 'knox'."""
    out: list[tuple[str, str]] = []
    for c in pl["counties"]:
        out.append((c.lower(), c))
        bare = re.sub(r"\s+county$", "", c, flags=re.I).strip()
        if bare:
            out.append((bare.lower(), c))
    for c in pl["cities"] + pl["neighborhoods"]:
        out.append((c.lower(), c))
    seen, uniq = set(), []
    for low, disp in sorted(out, key=lambda x: -len(x[0])):
        if low and low not in seen:
            seen.add(low)
            uniq.append((low, disp))
    return uniq


def find_place(text: str, profile: dict) -> str:
    """The first service-area place a text names, as a display name ('' when none)."""
    low = " %s " % str(text or "").lower()
    for name, disp in _match_names(places_of(profile)):
        if re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(name), low):
            return disp
    return ""


def split_place(topic: str, profile: dict) -> tuple[str, str]:
    """(the topic without its place, the place as a title writes it). 'how probate works in Knox County, TN'
    gives ('How probate works', 'Knox County'). A county the profile does not list is still read when the
    topic writes it out ('in Sample County')."""
    t = " ".join(str(topic or "").split()).strip(" .?!")
    pl = places_of(profile)
    place = ""
    for name, disp in _match_names(pl):
        rx = re.compile(r"(?:,?\s+\b(?:in|near|around|across|for|of)\s+)?(?<![A-Za-z0-9])%s(?![A-Za-z0-9])"
                        r"(?:\s+county)?(?:,?\s+(?:%s|%s)\b)?" % (re.escape(name), re.escape(pl["state"] or "zz"),
                                                                   re.escape(pl["state_name"] or "zz")), re.I)
        m = rx.search(t)
        if m:
            place = disp
            t = (t[:m.start()] + " " + t[m.end():]).strip(" ,.")
            break
    if not place:
        m = re.search(r",?\s+\b(?:in|near|around)\s+([A-Z][A-Za-z.' ]{1,40}? County)(?:,?\s+[A-Z]{2})?\s*$", t)
        if m:
            place = m.group(1).strip()
            t = t[:m.start()].strip(" ,.")
    t = re.sub(r"\s+", " ", t).strip(" ,.")
    return textrules.sentence_case(t), place


# Keywords too common in ordinary talk to say what a whole transcript is about ("days", "fast", "value").
WEAK = {"days", "fast", "quick", "quickly", "value", "worth", "how much", "estimate", "process", "steps", "agent",
        "listing", "tax", "trust", "reviews", "condition", "roof", "lease", "auction", "speed", "how long", "versus",
        "vs", "contents", "junk", "moving", "split", "military"}


def match_topic(text: str, strong_only: bool = False) -> dict | None:
    """The bank topic a text is about, by its keywords (most hits wins, the bank's order breaks a tie), or
    None when it is about none of them. strong_only leaves out words common in any talk (for a transcript)."""
    low = " %s " % re.sub(r"[^a-z0-9' ]+", " ", str(text or "").lower())
    best, best_n = None, 0
    for tid in ORDER:
        t = BY_ID[tid]
        n = 0
        for k in t["keywords"]:
            kk = re.sub(r"[^a-z0-9' ]+", " ", k.lower()).strip()
            if not kk or (strong_only and kk in WEAK):
                continue
            n += len(re.findall(r"(?<![a-z0-9])%s" % re.escape(kk), low))
        if n > best_n:
            best, best_n = t, n
    return best


def default_place(pl: dict, scope: str = "city", i: int = 0) -> str:
    """The place a topic names when the ask names none: a county for a court topic, else a city."""
    first = pl["counties"] if scope == "county" else pl["cities"]
    second = pl["cities"] if scope == "county" else pl["counties"]
    pool = first or second
    if pool:
        return pool[i % len(pool)]
    return pl["state_name"] or "your area"


def _vars(profile: dict, place: str, pl: dict | None = None) -> dict:
    pl = pl or places_of(profile)
    b = profile.get("business") or {}
    voice = profile.get("voice") or {}
    if place.lower().endswith("county"):
        county = place
    elif len(pl["counties"]) == 1:
        county = pl["counties"][0]
    else:
        county = "the county"
    owner = str(voice.get("sender_first_name") or b.get("owner_first_name") or "").strip()
    return {"place": place, "county": county, "state": pl["state"], "state_name": pl["state_name"] or "the state",
            "business": str(b.get("name") or "our company").strip(), "owner": owner,
            "brand": str(voice.get("brand_line") or "a local home buyer").strip(),
            "phone": str(b.get("phone") or "").strip(), "site": str(b.get("site") or "").strip()}


def facts_of(profile: dict) -> dict:
    """The business's own facts a copy line may state (houses_bought, years, reviews, days_to_close). Empty
    means the copy states none of them."""
    f = profile.get("facts") or {}
    return {k: v for k, v in f.items() if v not in (None, "")}


def findings(text: str, channel: str, *, facts: dict | None = None, extra: dict | None = None,
             label: str = "") -> list[str]:
    return ["%s%s" % (("%s: " % label) if label else "", f) for f in
            compliance.check(text, channel, facts=facts, extra=extra)]


_SEV = re.compile(r"(?:^|: )(BLOCK|WARN) ")


def split_checks(lines: list[str]) -> dict:
    """Check lines sorted into what blocks (never ships), what goes to a person (WARN), and packaging advice."""
    out = {"block": [], "warn": [], "advice": []}
    for ln in lines or []:
        m = _SEV.search(ln)
        out["block" if m and m.group(1) == "BLOCK" else ("warn" if m else "advice")].append(ln)
    return out


def blocks(text: str, channel: str, **kw) -> list:
    return compliance.blocking(compliance.check(text, channel, **kw))


def page_findings(text: str, *, facts: dict | None = None, extra: dict | None = None) -> list:
    """compliance.check for a landing page, minus one conflict inside the rules: the page must carry the
    "Equal Housing Opportunity" line (PAGE-EHO), and the machine-words list blocks "opportunity". The words
    are read again with that one phrase taken out, so the required line never blocks its own page."""
    f = compliance.check(text, "landing_page", facts=facts, extra=extra)
    if not any(x.rule == "G-AIWORDS" for x in f):
        return f
    f = [x for x in f if x.rule != "G-AIWORDS"]
    tells = textrules.tells(compliance.EHO.sub("Equal Housing", text or ""))
    if tells:
        f.append(compliance.Finding("G-AIWORDS", compliance.BLOCK, "machine-written words",
                                    ", ".join(sorted(set(x.lower() for x in tells))[:4])))
    return f


def ungrounded_numbers(text: str, source: str) -> list[str]:
    """Numbers a draft states that its source never says ('3' in a draft about a clip that never says 3).
    A drafted line with one goes back to the template: the model never decides what is true."""
    have = {n.replace(",", "").rstrip(".") for n in NUM_RX.findall(source or "")}
    out = []
    for n in NUM_RX.findall(text or ""):
        k = n.replace(",", "").rstrip(".")
        if k and k not in have and n not in out:
            out.append(n)
    return out


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text or ""))


def _hook_ok(hook: str) -> list[str]:
    out = []
    n = word_count(hook)
    if not 6 <= n <= 12:
        out.append("the hook card has %d words (6 to 12)" % n)
    out += ["hook card: %s" % f for f in compliance.check(hook, "social_post") if f.severity == compliance.BLOCK]
    return out


# ---------------------------------------------------------------------- the calendar
def _query_rows(rows: list[dict]) -> list[dict]:
    """Rows by query: impressions and clicks summed, position weighted by impressions, pages kept."""
    by: dict[str, dict] = {}
    for r in rows or []:
        q = str(r.get("query") or "").strip().lower()
        if not q:
            continue
        d = by.setdefault(q, {"query": q, "impressions": 0, "clicks": 0, "_pos": 0.0, "pages": []})
        imps = float(r.get("impressions") or 0)
        d["impressions"] += imps
        d["clicks"] += float(r.get("clicks") or 0)
        d["_pos"] += float(r.get("position") or 0) * max(imps, 1.0)
        d.setdefault("_w", 0.0)
        d["_w"] += max(imps, 1.0)
        if r.get("page"):
            d["pages"].append((str(r["page"]), imps, float(r.get("position") or 0)))
    out = []
    for d in by.values():
        d["position"] = round(d.pop("_pos") / (d.pop("_w") or 1.0), 1)
        d["pages"].sort(key=lambda x: -x[1])
        d["page"] = d["pages"][0][0] if d["pages"] else ""
        out.append(d)
    return out


def search_picks(rows: list[dict], profile: dict) -> list[dict]:
    """The topics Search Console says to make first: a query sitting on page two (positions 8 to 20, real
    impressions) or naming a place in the service area, mapped to a bank topic, best first. Each pick
    keeps its evidence (the query, its position and impressions, the page that ranks)."""
    if not rows:
        return []
    names = [n for n, _ in _match_names(places_of(profile))]
    qrows = _query_rows(rows)
    striking = {r["query"] for r in gsc.striking_distance(qrows)}
    local = {r["query"] for r in gsc.local_intent(qrows, names)}
    best: dict[str, dict] = {}
    for r in qrows:
        t = match_topic(r["query"])
        if not t:
            continue
        score = math.log10(1.0 + r["impressions"]) + (2.0 if r["query"] in striking else 0.0) + \
            (1.0 if r["query"] in local else 0.0)
        if r["query"] not in striking and r["query"] not in local:
            score -= 1.0
        pick = {"topic": t["id"], "query": r["query"], "position": r["position"], "impressions": int(r["impressions"]),
                "page": r["page"], "place": find_place(r["query"], profile), "striking": r["query"] in striking,
                "local": r["query"] in local, "score": round(score, 3)}
        if t["id"] not in best or score > best[t["id"]]["score"]:
            best[t["id"]] = pick
    return sorted(best.values(), key=lambda p: -p["score"])


MAP_STATUSES = ("missing", "weak")
MAP_VIDEO_TYPES = ("post", "situation")
GAP_LABEL = "AI answers leave you out of this one"
SOURCE_WORDS = {"search": "Search Console", "map": "the keyword map", "gap": "the questions AI answers leave you out of",
                "bank": "the seller topic bank"}


def _avatar_topic(aid: str) -> dict | None:
    """The first bank topic for a seller situation (videoblog's topic to avatar table, read lazily)."""
    try:
        from .videoblog import BANK_AVATAR
    except ImportError:
        return None
    for tid in ORDER:
        if BANK_AVATAR.get(tid) == aid and aid:
            return BY_ID[tid]
    return None


def _map_key(r: dict) -> tuple:
    pri, vol = r.get("priority"), r.get("volume")
    return (pri is None, -(pri or 0.0), vol is None, -(vol or 0), str(r.get("keyword") or ""))


def map_picks(keyword_map: list[dict] | None, profile: dict) -> list[dict]:
    """The topics the keyword map says to make next: the main searches of its missing and weak pages that a video
    and its post answer (questions and seller situations), best priority first (a row with no priority after the
    numbered ones), each to a bank topic by its words, else by its seller situation, with the map row as evidence."""
    out, seen = [], set()
    rows = [r for r in keyword_map or [] if r.get("main") and r.get("status") in MAP_STATUSES and
            r.get("page_type") in MAP_VIDEO_TYPES]
    for r in sorted(rows, key=_map_key):
        t = match_topic(str(r.get("keyword") or "")) or _avatar_topic(str(r.get("cluster") or ""))
        if not t or t["id"] in seen:
            continue
        seen.add(t["id"])
        out.append({"topic": t["id"], "source": "map", "query": str(r.get("keyword") or ""),
                    "place": find_place(str(r.get("keyword") or ""), profile), "status": r.get("status"),
                    "volume": r.get("volume"), "volume_scope": r.get("volume_scope"), "priority": r.get("priority"),
                    "page": str(r.get("target_url") or "") if r.get("status") == "weak" else "",
                    "position": r.get("position"), "cluster": str(r.get("cluster") or "")})
    return out


def gap_picks(content_gaps: list[dict] | None, profile: dict) -> list[dict]:
    """The questions AI answers leave the business out of (the gaps the AI answer check saves), each to a bank topic
    by its words, else by its seller situation."""
    out, seen = [], set()
    for g in content_gaps or []:
        q = str((g or {}).get("question") or "").strip()
        t = match_topic(q) or _avatar_topic(str((g or {}).get("avatar") or "")) if q else None
        if not t or t["id"] in seen:
            continue
        seen.add(t["id"])
        out.append({"topic": t["id"], "source": "gap", "query": q, "place": find_place(q, profile),
                    "engines": list(g.get("engines") or []), "cluster": str(g.get("avatar") or "")})
    return out


def source_words(sources) -> str:
    """'Search Console, the keyword map and the seller topic bank': what a plan was built from, in words."""
    names = [SOURCE_WORDS[s] for s in ("search", "map", "gap", "bank") if s in set(sources or [])]
    if not names:
        return SOURCE_WORDS["bank"]
    return names[0] if len(names) == 1 else "%s and %s" % (", ".join(names[:-1]), names[-1])


def _why(pick: dict) -> str:
    if pick.get("source") == "map":
        vol = pick.get("volume")
        demand = ("%s searches a month (%s)" % (vol, pick.get("volume_scope") or "no scope") if vol is not None
                  else "no volume data")
        state = "its page is weak" if pick.get("status") == "weak" else "no page answers it yet"
        return "the keyword map: '%s', %s, %s" % (pick["query"], demand, state)
    if pick.get("source") == "gap":
        engines = ", ".join(pick.get("engines") or [])
        return "%s: '%s'%s" % (GAP_LABEL, pick["query"], (" (%s)" % engines) if engines else "")
    bits = "'%s' sits at position %s with %d impressions" % (pick["query"], pick["position"], pick["impressions"])
    if pick.get("striking"):
        bits += ", one good page from page one"
    return "Search Console: " + bits


def _post(pid: str, v: dict) -> dict:
    p = POST_BY_ID[pid]
    topic, angle = _fill(p["topic"], v), _fill(p["angle"], v)
    f = compliance.check("%s. %s" % (topic, angle), "gbp_post")
    return {"id": pid, "topic": topic, "angle": angle, "cta": p["cta"],
            "checks": [str(x) for x in f], "ok": not compliance.blocking(f)}


def _posts_for(t: dict, v: dict, n: int, used: set, recent: set) -> list[dict]:
    pair = t.get("gbp_pair") or ""
    order = [pair] if pair and pair not in recent else []
    rest = [p["id"] for p in POSTS if p["id"] not in order]
    order += [p for p in rest if p not in recent] + [p for p in rest if p in recent]
    out = []
    for pid in order:
        if len(out) >= n:
            break
        if pid in used and len(used) < len(POSTS):
            continue
        post = _post(pid, v)
        if not post["ok"]:
            continue
        out.append(post)
        used.add(pid)
    return out


BLOG_STEP = "post the same week (video_blog)"
LINK_RANK = {"data": 0, "guide": 1, "video": 2, "page": 3}


def best_link_asset(assets: list[dict] | None) -> dict | None:
    """The published post most worth a link push (local data first, then a guide, then the newest), the same
    order inbound/videoblog.best_asset uses."""
    live = [a for a in assets or [] if str((a or {}).get("url") or "").startswith("http")]
    if not live:
        return None
    newest = sorted(live, key=lambda a: str(a.get("published") or ""), reverse=True)
    return sorted(newest, key=lambda a: LINK_RANK.get(a.get("kind"), 4))[0]


def calendar(profile: dict, weeks: int = 4, gsc_rows: list[dict] | None = None, *, start: date | None = None,
             today: date | None = None, exclude=None, exclude_posts=None, posts_per_week: int = 1,
             shorts_per_video: int = 3, link_assets: list[dict] | None = None, keyword_map: list[dict] | None = None,
             content_gaps: list[dict] | None = None) -> dict:
    """The next weeks of content: one local YouTube video a week (from Search Console's page-two and local
    queries when rows are given, then the keyword map's missing and weak pages and the questions AI answers leave
    the business out of, taken in turn, then the seller topic bank), the Shorts each video yields, posts_per_week
    Business Profile post topics a week (one by default), and one page update. exclude lists topic ids
    planned recently (they come last), exclude_posts the post ids used recently. Each week's video gets its
    blog post the same week (video_blog), and that post, once published, is the week's Business Profile post
    (handed to the post stage then; the bank topics stay as the backup). link_assets (the business's published
    posts, given only when the link builder is installed) adds one link push a month, in the first week of the
    month, for the best of them (link_outreach). With no keyword map and no gaps the plan is what it was before."""
    weeks = max(1, min(int(weeks or 4), 12))
    start = start or next_monday(today or date.today())
    pl = places_of(profile)
    rows = list(gsc_rows or [])
    picks = search_picks(rows, profile) if rows else []
    skip = set(exclude or [])
    chosen: list[dict] = []
    for pk in picks:
        if pk["topic"] in skip or any(c["topic"] == pk["topic"] for c in chosen):
            continue
        chosen.append(dict(pk, source="search"))
        if len(chosen) >= weeks:
            break
    mp, gp = map_picks(keyword_map, profile), gap_picks(content_gaps, profile)
    turns = [x for pair in zip(mp, gp) for x in pair] + mp[len(gp):] + gp[len(mp):]
    for pk in turns:
        if len(chosen) >= weeks:
            break
        if pk["topic"] in skip or any(c["topic"] == pk["topic"] for c in chosen):
            continue
        chosen.append(pk)
    for tid in [t for t in ORDER if t not in skip] + [t for t in ORDER if t in skip]:
        if len(chosen) >= weeks:
            break
        if not any(c["topic"] == tid for c in chosen):
            chosen.append({"topic": tid, "source": "bank", "place": ""})
    qrows = _query_rows(rows)
    split = gsc.cannibalized([r for r in rows if r.get("query") and r.get("page")]) if rows else []
    held = held_pages(keyword_map)
    imps = _page_impressions(rows)
    used_posts: set = set()
    recent_posts = set(exclude_posts or [])
    turn = {"county": 0, "city": 0}
    out_weeks = []
    for i, c in enumerate(chosen):
        t = BY_ID[c["topic"]]
        scope = t["scope"]
        place = c.get("place") or ""
        if not place:
            place = default_place(pl, scope, turn[scope])
            turn[scope] += 1
        v = _vars(profile, place, pl)
        titles = ytmeta.titles(t["subject"], place, pl["state"])
        video = {"topic": t["id"], "subject": t["subject"], "place": place, "title": titles[0], "titles": titles,
                 "care": bool(t.get("care")), "source": c.get("source") or "bank",
                 "why": _why(c) if c.get("source") in ("search", "map", "gap") else
                 "the seller topic bank (what sellers ask most)",
                 "evidence": {k: c.get(k) for k in ("query", "position", "impressions", "page", "volume", "priority",
                                                    "status", "engines") if c.get(k) not in (None, "", [])}}
        shorts = [dict(s, checks=_hook_ok(s["hook"])) for s in t["shorts"][:max(0, shorts_per_video)]]
        posts = _posts_for(t, v, max(0, posts_per_week), used_posts, recent_posts)
        page = _page_update(t, place, c, qrows, split, i, held=held, imps=imps)
        wk = start + timedelta(days=7 * i)
        week = {"week": i + 1, "starts": wk.isoformat(), "starts_text": _day(wk), "video": video, "shorts": shorts,
                "gbp_posts": posts, "page_update": page,
                "blog": {"step": BLOG_STEP, "workflow": "video_blog", "from": titles[0]},
                # The week's Business Profile post is the post made from its video, handed to the post stage when
                # the post is marked published (videoblog saves it then); the bank topics above are the backup.
                "gbp_from_post": {"from": titles[0], "workflow": "video_blog", "draft": "post_ready",
                                  "when": "handed to the post stage when the blog post is marked published"}}
        best = best_link_asset(link_assets) if link_assets is not None else None
        if best and wk.day <= 7:
            week["link_push"] = {"asset": str(best.get("title") or best["url"]), "url": best["url"],
                                 "workflow": "link_outreach"}
        out_weeks.append(week)
    src = {c.get("source") or "bank" for c in chosen}
    sources = [s for s in ("search", "map", "gap", "bank") if s in src]
    if src <= {"search", "bank"}:
        source = "search" if src == {"search"} else ("mixed" if "search" in src else "bank")
    else:
        source = sources[0] if len(sources) == 1 else "mixed"
    notes = []
    if not rows and not (mp or gp):
        notes.append("No Search Console rows were given, so every week comes from the seller topic bank.")
    elif not rows:
        notes.append("No Search Console rows were given, so the weeks come from %s." % source_words(sources))
    elif not picks:
        notes.append("Search Console had no page-two or local seller queries to build on yet, so %s filled the "
                     "weeks." % source_words([s for s in sources if s != "search"] or ["bank"]))
    if keyword_map and not mp:
        notes.append("The keyword map has no missing or weak page a video answers right now.")
    if link_assets is not None and not best_link_asset(link_assets):
        notes.append("No post is marked published yet, so there is no link push this month.")
    return {"start": start.isoformat(), "weeks": out_weeks, "source": source, "sources": sources, "notes": notes,
            "search": {"rows": len(rows), "queries": len(qrows), "picks": len(picks), "split_queries": len(split)},
            "map": {"rows": len(keyword_map or []), "picks": len(mp)},
            "gaps": {"questions": len(content_gaps or []), "picks": len(gp)}}


def held_pages(keyword_map: list[dict] | None) -> dict[str, list[tuple[str, str]]]:
    """The seller situations the site already has a page for, read from the keyword map: {avatar id: [(the page's
    main search, its address), ...]} best first, from each situation page the map found on the site (have, weak or
    conflict). A situation can have several (the as-is page and the code violations page both serve a house that
    needs work)."""
    out: dict[str, list[tuple[str, str]]] = {}
    rows = [r for r in keyword_map or [] if isinstance(r, dict) and r.get("main")]
    for r in sorted(rows, key=_map_key):
        if r.get("page_type") == "situation" and r.get("status") in ("have", "weak", "conflict") and r.get("target_url"):
            aid, url = str(r.get("cluster") or ""), str(r["target_url"])
            if aid and url not in [u for _k, u in out.get(aid, [])]:
                out.setdefault(aid, []).append((str(r.get("keyword") or ""), url))
    return out


def held_page_for(t: dict, held: dict | None) -> str:
    """The page a bank topic's week updates: of the site's pages for its seller situation, the one whose search
    shares the most words with the topic (its subject and its keywords), else the situation's best page; "" when
    the site has none."""
    pages = (held or {}).get(_topic_avatar(t["id"])) or []
    if not pages:
        return ""
    want = _topic_words(" ".join([t.get("subject") or ""] + list(t.get("keywords") or [])))
    best = max(pages, key=lambda kv: len(want & _topic_words(kv[0])))
    return best[1] if want & _topic_words(best[0]) else pages[0][1]


_FILLER = frozenset("a an the in of to for with my your and or".split())


def _topic_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if w not in _FILLER}


def _topic_avatar(tid: str) -> str:
    try:
        from .videoblog import BANK_AVATAR
    except ImportError:
        return ""
    return str(BANK_AVATAR.get(tid) or "")


def _page_impressions(rows: list[dict]) -> dict[str, int]:
    out: dict[str, float] = {}
    for r in rows or []:
        u = str(r.get("page") or "").strip().rstrip("/")
        if u:
            out[u] = out.get(u, 0.0) + float(r.get("impressions") or 0)
    return {u: int(round(v)) for u, v in out.items()}


def _page_update(t: dict, place: str, pick: dict, qrows: list[dict], split: list[dict], i: int, *,
                 held: dict | None = None, imps: dict | None = None) -> dict:
    """The week's page action, with when it is done and the number to watch with today's value. A topic whose
    seller situation already has a page on the site updates that page; only a topic with no page drafts one (live
    2026-12-08: a site with its own inherited, as-is and landlord pages was told to draft all three again)."""
    if pick.get("source") == "search" and pick.get("page"):
        return {"action": "update", "page": pick["page"], "query": pick["query"], "position": pick["position"],
                "impressions": pick["impressions"],
                "why": "it ranks at %s for '%s'; add the local facts and embed this week's video" % (
                    pick["position"], pick["query"]),
                "done_when": "it ranks at 7 or better for '%s'" % pick["query"],
                "watch": "its position, today %s, on %s impressions" % (pick["position"], pick["impressions"])}
    if pick.get("source") == "map" and pick.get("page"):
        at = pick.get("position")
        return {"action": "update", "page": pick["page"], "query": pick["query"],
                "why": "the keyword map says this page is weak for '%s'; put the search in its title and first "
                       "lines, answer it under a question heading, and embed this week's video" % pick["query"],
                "done_when": "its title holds '%s' and it ranks at 10 or better" % pick["query"],
                "watch": "its position for '%s', today %s" % (pick["query"], at if at is not None else "no data")}
    if i < len(split):
        s = split[i]
        pages = [p[0] for p in s["pages"][:2]]
        return {"action": "merge", "page": pages[0] if pages else "", "query": s["query"], "pages": pages,
                "why": "two pages split '%s'; pick one to answer it and link the other to it" % s["query"],
                "done_when": "one page answers '%s'" % s["query"],
                "watch": "pages splitting it, today %d" % len(pages)}
    url = held_page_for(t, held)
    if url:
        at = (imps or {}).get(url.rstrip("/"))
        return {"action": "update", "page": url, "query": "",
                "why": "the site already has this page; add what this week's video teaches and embed the video",
                "done_when": "this week's video is embedded on the page",
                "watch": "Search Console impressions for the page, today %s" % (
                    at if at is not None else "no data (connect Search Console)")}
    topic = "%s in %s" % (t["page_h1"].split(" in {place}")[0].rstrip(), place) if "{place}" in t["page_h1"] \
        else "%s in %s" % (t["subject"], place)
    return {"action": "draft", "page": "", "topic": topic.lower()[:1] + topic[1:] if topic else topic,
            "why": "draft or refresh the page for this topic with page_draft and embed the video once it is up",
            "done_when": "the page is live with this week's video embedded and passes the doorway check",
            "watch": "Search Console impressions for the page, today no data (no page yet)"}


def calendar_lines(cal: dict) -> list[str]:
    """Short lines for Slack: one or two a week."""
    out = []
    for w in cal["weeks"]:
        v = w["video"]
        why = v["why"] if v.get("evidence") else "topic bank"
        out.append("Week %d (%s): video %s (%s)." % (w["week"], w["starts_text"], v["title"], why))
        posts = "; ".join(p["topic"] for p in w["gbp_posts"]) or "none"
        if w.get("gbp_from_post"):
            posts = "this week's blog post once published (backup: %s)" % posts
        pu = w["page_update"]
        page = {"update": "update %s" % pu.get("page"), "merge": "merge the pages splitting '%s'" % pu.get("query"),
                "draft": "draft '%s'" % pu.get("topic")}.get(pu.get("action"), "")
        blog = "; %s" % w["blog"]["step"] if w.get("blog") else ""
        out.append("  %d Shorts; posts: %s; page: %s%s." % (len(w["shorts"]), posts, page, blog))
        if w.get("link_push"):
            out.append("  Link push for %s (link_outreach)." % w["link_push"]["asset"])
    return out


def calendar_markdown(cal: dict, business: str = "") -> str:
    said = source_words(cal["sources"]) if cal.get("sources") else {
        "search": "Search Console", "mixed": "Search Console and the seller topic bank"}.get(cal["source"],
                                                                                            "the seller topic bank")
    lines = ["# Content plan%s" % (" for %s" % business if business else ""), "",
             "Weeks starting %s. Source: %s." % (cal["start"], said), ""]
    for n in cal.get("notes") or []:
        lines.append("- %s" % n)
    for w in cal["weeks"]:
        v = w["video"]
        lines += ["", "## Week %d, %s" % (w["week"], w["starts_text"]), "",
                  "**Video:** %s" % v["title"], "", "Alternates: %s" % "; ".join(v["titles"][1:]), "",
                  "Why: %s." % v["why"]]
        if v.get("care"):
            lines.append("Care: %s" % CARE_NOTE)
        if v["topic"] == "foreclosure":
            lines.append("Care: %s" % FORECLOSURE_NOTE)
        lines += ["", "**Shorts it should yield** (cut them with cut_plan once the video is filmed):"]
        for s in w["shorts"]:
            lines.append("- %s (payoff: %s)" % (s["hook"], s["payoff"]))
        lines += ["", "**Business Profile posts:**"]
        if w.get("gbp_from_post"):
            lines.append("- The post made from this week's video (%s), handed to the post stage when the blog post "
                         "is marked published. The topic below is the backup if it is not." % w["gbp_from_post"]["from"])
        for p in w["gbp_posts"]:
            lines.append("- %s: %s Button: %s." % (p["topic"], p["angle"], p["cta"].replace("_", " ").lower()))
        pu = w["page_update"]
        lines += ["", "**Page:** %s%s." % (pu.get("page") or pu.get("topic") or "", (" (%s)" % pu["why"]) if pu.get("why") else "")]
        if pu.get("done_when"):
            lines.append("Done when: %s. Watch: %s." % (pu["done_when"], pu["watch"]))
        if w.get("blog"):
            lines += ["", "**Blog post:** the same week, written from the video's captions with video_blog (the "
                          "Business Profile post, the social captions and the Shorts come with it)."]
        if w.get("link_push"):
            lines += ["", "**Link push:** %s (%s), pitched with link_outreach." % (w["link_push"]["asset"],
                                                                                w["link_push"]["url"])]
    return "\n".join(lines) + "\n"


def calendar_rows(cal: dict) -> list[dict]:
    rows = []
    for w in cal["weeks"]:
        v = w["video"]
        rows.append({"week": w["week"], "starts": w["starts"], "type": "video", "topic": v["title"],
                     "place": v["place"], "why": v["why"]})
        for s in w["shorts"]:
            rows.append({"week": w["week"], "starts": w["starts"], "type": "short", "topic": s["hook"],
                         "place": v["place"], "why": "from the week's video"})
        if w.get("gbp_from_post"):
            rows.append({"week": w["week"], "starts": w["starts"], "type": "business profile post",
                         "topic": "the post made from %s" % w["gbp_from_post"]["from"], "place": "",
                         "why": w["gbp_from_post"]["when"]})
        for p in w["gbp_posts"]:
            rows.append({"week": w["week"], "starts": w["starts"], "type": "business profile post", "topic": p["topic"],
                         "place": "", "why": ("backup: %s" % p["angle"]) if w.get("gbp_from_post") else p["angle"]})
        pu = w["page_update"]
        rows.append({"week": w["week"], "starts": w["starts"], "type": "page %s" % pu.get("action"),
                     "topic": pu.get("page") or pu.get("topic") or "", "place": v["place"], "why": pu.get("why", "")})
        if w.get("blog"):
            rows.append({"week": w["week"], "starts": w["starts"], "type": "blog post", "topic": v["title"],
                         "place": v["place"], "why": w["blog"]["step"]})
        if w.get("link_push"):
            rows.append({"week": w["week"], "starts": w["starts"], "type": "link push",
                         "topic": w["link_push"]["asset"], "place": "", "why": "link_outreach: %s" % w["link_push"]["url"]})
    return rows


# ---------------------------------------------------------------------- one video on paper
def _subject(raw: str, t: dict | None) -> str:
    words = word_count(raw)
    if t and (words <= 2 or raw.lower().strip(" ?") in [k.lower() for k in t["keywords"]]):
        return t["subject"]
    return textrules.sentence_case(raw.strip(" ?")) if raw else (t["subject"] if t else "Selling a house")


def _generic_topic(subject: str) -> dict:
    """A skeleton for a topic outside the bank: the shape stays, the speaker's own points go in the slots."""
    s = subject.lower()
    return {"id": "", "subject": subject, "scope": "city", "care": False, "keywords": [],
            "hook": "This video covers %s in {place}, step by step." % s,
            "promise": "the short answer, the steps, and what is different in {place}",
            "page_h1": "%s in {place}" % subject,
            "page_intro": "Here is %s in {place}, explained in plain words." % s,
            "steps": [("The short answer", ["[say the answer in one or two sentences]"]),
                      ("The first step", ["[the first thing a seller should know]"]),
                      ("The next step", ["[what comes next, and who helps with it]"]),
                      ("What trips people up", ["[the mistake you see most, and how to avoid it]"])],
            "local": [("what is different about this in {place}", "a local office's web page, or your own deals")],
            "objections": [("What does it cost to get an offer?",
                            "Nothing. Getting an offer costs nothing, and you don't have to take it.")],
            "shorts": [], "broll": ["a street of houses with the numbers out of frame", "a hand holding house keys"],
            "thumb": ["Before you sell", "Step by step"], "device": "one clear object that names the topic",
            "tags": [s], "gbp": None, "gbp_pair": "post_process"}


def _lines(section: str, items: list, v: dict) -> list[dict]:
    return [{"section": section, "line": _fill(x, v)} for x in items]


def _outline(t: dict, subject: str, v: dict, minutes: int, hook: str | None) -> list[dict]:
    total_words = minutes * WPM
    secs = []
    hook_line = hook or _fill(t["hook"], v)
    cred = "I'm %s with %s, %s in %s." % (v["owner"], v["business"], v["brand"], v["place"]) if v["owner"] else \
        "This is %s, %s in %s." % (v["business"], v["brand"], v["place"])
    promise = ["By the end, you will know %s." % _fill(t["promise"], v), cred,
               "If you would rather talk it through, the link in the description reaches us."]
    steps_lines: list[dict] = []
    for k, (name, anchors) in enumerate(t["steps"], 1):
        steps_lines.append({"section": "steps", "line": "Step %d: %s." % (k, name), "step": k, "step_name": name})
        steps_lines += [{"section": "steps", "line": _fill(a, v), "step": k} for a in anchors]
    local_lines = [{"section": "local", "line": "Here is how this works in %s." % v["place"]}]
    figures = []
    for fact, source in t["local"]:
        f, s = _fill(fact, v), _fill(source, v)
        figures.append({"fact": f, "source": s})
        local_lines.append({"section": "local", "line": SLOT % (f, s), "figure": len(figures)})
    obj_lines = [{"section": "objections", "line": "Here are the questions people ask most."}]
    for q, a in t["objections"]:
        obj_lines.append({"section": "objections", "line": q, "question": True})
        obj_lines.append({"section": "objections", "line": a})
    ask = ["If you want an offer on a house in %s, call or text us, or use the link in the description." % v["place"],
           "Getting an offer costs nothing, and you don't have to take it."]
    bodies = {"hook": [{"section": "hook", "line": hook_line}],
              "promise": [{"section": "promise", "line": x} for x in promise],
              "steps": steps_lines, "local": local_lines, "objections": obj_lines,
              "ask": [{"section": "ask", "line": x} for x in ask]}
    names = {"hook": "Hook", "promise": "Promise", "steps": "The steps", "local": "In %s" % v["place"],
             "objections": "Questions people ask", "ask": "The one ask"}
    at = 0.0
    for key, share in SHARES:
        words = int(round(total_words * share))
        secs.append({"key": key, "name": names[key], "words": words, "start_s": round(at, 1),
                     "lines": bodies[key]})
        at += words / (WPM / 60.0)
    steps = next(s for s in secs if s["key"] == "steps")
    n = max(1, len(t["steps"]))
    per = (steps["words"] / (WPM / 60.0)) / n
    for ln in steps["lines"]:
        if ln.get("step_name"):
            ln["start_s"] = round(steps["start_s"] + per * (ln["step"] - 1), 1)
    for s in secs:
        s["figures"] = figures if s["key"] == "local" else []
    return secs


def _chapters(secs: list[dict], place: str) -> list[tuple[float, str]]:
    ch: list[tuple[float, str]] = [(0.0, "What this video covers")]
    for s in secs:
        if s["key"] == "steps":
            for ln in s["lines"]:
                if ln.get("step_name"):
                    ch.append((ln["start_s"], "Step %d: %s" % (ln["step"], ln["step_name"].lower()[:1] + ln["step_name"][1:])))
        elif s["key"] == "local":
            ch.append((s["start_s"], "How it works in %s" % place))
        elif s["key"] == "objections":
            ch.append((s["start_s"], "Questions people ask"))
        elif s["key"] == "ask":
            ch.append((s["start_s"], "Getting an offer"))
    fixed = [ch[0]]
    for t_, name in ch[1:]:
        if t_ - fixed[-1][0] >= 10:
            fixed.append((float(t_), textrules.sentence_case(name)))
    return fixed


def _tags(t: dict, subject: str, place: str, pl: dict) -> list[str]:
    p = place.lower()
    base = [x.lower() for x in t.get("tags") or []]
    out = [subject.lower().rstrip("?"), "%s %s" % (base[0] if base else subject.lower(), p)]
    out += base
    out += ["sell my house %s" % p, "we buy houses %s" % p, "cash home buyers %s" % p, "sell house as is %s" % p,
            "%s home buyer" % p, "sell my house fast %s" % p, "%s %s" % (p, pl["state_name"].lower())]
    out += ["cash offer %s" % p, "sell house %s" % p, "home sellers %s" % p, "selling a house %s" % p]
    seen, keep = set(), []
    for tag in out:
        tag = re.sub(r"\s+", " ", tag).strip(" ,")
        if not tag or tag in seen or len(tag) > 60:
            continue
        seen.add(tag)
        keep.append(tag)
    keep = keep[:15]
    while keep and sum(len(x) for x in keep) + len(keep) - 1 > ytmeta.TAGS_MAX_CHARS:
        keep.pop()
    return keep


def _thumb_text(t: dict, title: str) -> str:
    title_words = set(re.findall(r"[a-z']+", title.lower()))
    for opt in list(t.get("thumb") or []) + ["Before you sell", "Step by step"]:
        words = set(re.findall(r"[a-z']+", opt.lower()))
        if len(opt.split()) <= 3 and words and not words <= title_words:
            return opt
    return ""


def _summary(t: dict, subject: str, v: dict) -> str:
    return _clean("This video covers %s in %s, %s. It walks through %s. It also answers the questions people ask "
                  "most. %s is %s in %s. If you want an offer on a house, the link above reaches us." % (
                      subject.lower()[:1] + subject[1:], v["place"], v["state_name"], _fill(t["promise"], v),
                      v["business"], v["brand"], v["place"]))


def video_plan(topic: str, profile: dict, *, minutes: int | None = None, link: str | None = None,
               summary: str | None = None, hook: str | None = None) -> dict:
    """One video planned on paper: a 6 to 12 minute outline in the house skeleton (hook, promise with the soft
    push, the steps, the local specifics with a source slot for every figure, objections, one ask), the
    two-table run of show, a shot list and b-roll, three place-led titles, a description led by a tracked
    link, the chapter plan, 10 to 15 tags, a thumbnail brief, and the Shorts it should yield. summary and hook
    replace the template's description paragraph and opening line (a model draft) when they pass the rules."""
    pl = places_of(profile)
    raw, place = split_place(topic, profile)
    bank = match_topic(topic)
    subject = _subject(raw, bank)
    t = bank or _generic_topic(subject)
    if not place:
        place = default_place(pl, t["scope"])
    v = _vars(profile, place, pl)
    minutes = max(6, min(int(minutes or 8), 12))
    notes: list[str] = []
    if hook:
        if blocks(hook, "social_post") or word_count(hook) > 40:
            notes.append("the drafted opening line broke a rule, so the template's line stands")
            hook = None
    secs = _outline(t, subject, v, minutes, hook)
    chapters = _chapters(secs, place)
    titles = ytmeta.titles(subject, place, pl["state"])
    link = (v["site"] if link is None else link) or ""
    summ = _summary(t, subject, v)
    if summary:
        bad = blocks(summary, "social_post")
        if bad or ungrounded_numbers(summary, plan_ground({"outline": secs, "figures": [], "summary": summ})):
            notes.append("the drafted description broke a rule or stated a number the plan does not, so the "
                         "template's paragraph stands")
        else:
            summ = _clean(summary)
    campaign = ytmeta.slug(subject)[:40]
    desc = ytmeta.description(summ, link, place, chapters, campaign=campaign)
    tags = _tags(t, subject, place, pl)
    thumb = ytmeta.thumbnail_brief(subject, place)
    thumb["device"] = t.get("device") or thumb["device"]
    thumb["text_options"] = [x for x in list(t.get("thumb") or []) + thumb["text_options"] if len(x.split()) <= 3][:4]
    thumb_text = _thumb_text(t, titles[0])
    meta = {"title": titles[0], "description": desc, "chapters": chapters, "tags": tags, "thumbnail_text": thumb_text}
    checks = ["packaging: %s" % p for p in ytmeta.check(meta, place)]
    for i, title in enumerate(titles, 1):
        checks += findings(title, "video_title", label="title %d" % i)
    checks += findings(summ, "social_post", facts=facts_of(profile), label="description")
    checks += findings(secs[0]["lines"][0]["line"], "social_post", label="opening line")
    if thumb_text:
        checks += findings(thumb_text, "video_title", label="thumbnail")
    checks += [c for i, (_, name) in enumerate(chapters, 1) for c in findings(name, "video_title", label="chapter %d" % i)]
    # Every spoken line is public too: what blocks there is said (a business name such as "Top Dollar" would be).
    n = 0
    for s in secs:
        for ln in s["lines"]:
            n += 1
            if n == 1 or ln.get("figure"):
                continue
            checks += ["spoken line %d: %s" % (n, f) for f in blocks(ln["line"], "social_post", facts=facts_of(profile))]
    shorts = []
    for s in t.get("shorts") or []:
        problems = _hook_ok(s["hook"])
        shorts.append({"hook": s["hook"], "payoff": s["payoff"], "checks": problems,
                       "note": "cut it from the long video with cut_plan once it is filmed; the payoff must be said "
                               "in the clip"})
    ros, assets = _run_of_show(secs, t, v)
    needs = []
    if not link:
        needs.append("business.site in the inbound profile: the description has no tracked link until it is set")
    if not v["owner"]:
        needs.append("voice.sender_first_name in the inbound profile: the credibility line names the business only")
    blocking = split_checks(checks)["block"]
    return {"topic": topic, "subject": subject, "place": place, "state": pl["state"], "bank": t["id"] or None,
            "minutes": minutes, "words": sum(s["words"] for s in secs), "care": bool(t.get("care")),
            "care_notes": ([CARE_NOTE] if t.get("care") else []) + ([FORECLOSURE_NOTE] if t["id"] == "foreclosure" else []),
            "outline": secs, "figures": next((s["figures"] for s in secs if s["key"] == "local"), []),
            "run_of_show": ros, "assets": assets, "shot_list": _shot_list(t, v), "broll": list(t.get("broll") or []),
            "titles": titles, "summary": summ, "description": desc, "link": link, "chapters": chapters,
            "tags": tags, "thumbnail": dict(thumb, text=thumb_text), "shorts": shorts, "checks": checks,
            "blocking": blocking, "privacy": list(PRIVACY), "needs_a_person": list(NEEDS_A_PERSON), "needs": needs,
            "notes": notes}


def _run_of_show(secs: list[dict], t: dict, v: dict) -> tuple[list[dict], list[dict]]:
    """Table 1: every anchor line, Camera or Screen, and what the viewer sees (You, Motion S#, Page P#,
    Footage V#). Table 2: every asset those lines call for, with who makes it and its file."""
    rows, assets = [], []
    s_n = p_n = 0

    def asset(kind: str, prefix: str, n: int, what: str, maker: str, ext: str, privacy: str) -> str:
        aid = "%s%d" % (prefix, n)
        assets.append({"id": aid, "kind": kind, "what": what, "maker": maker,
                       "file": "%s_%s.%s" % (aid, ytmeta.slug(what)[:30], ext), "status": "needed", "privacy": privacy})
        return aid

    broll = list(t.get("broll") or [])
    n = 0
    anchor_seen: dict[int, int] = {}
    for s in secs:
        for ln in s["lines"]:
            n += 1
            mode, sees = "Camera", "You"
            if s["key"] == "steps" and not ln.get("step_name") and broll:
                # The second anchor line of each step plays over b-roll, so a talking stretch keeps moving.
                k = ln.get("step", 0)
                anchor_seen[k] = anchor_seen.get(k, 0) + 1
                if anchor_seen[k] == 2:
                    vid = (k - 1) % len(broll) + 1
                    sees = "You over Footage V%d: %s" % (vid, broll[vid - 1])
            if ln.get("step_name"):
                s_n += 1
                aid = asset("Motion", "S", s_n, "step card: %s" % ln["step_name"], "editor (a coded card, no stock "
                            "or generated image)", "mov", "none")
                sees = "You, then Motion %s: the step card" % aid
            elif ln.get("figure"):
                src = t["local"][ln["figure"] - 1][1]
                if re.search(r"\b(page|site|search|register|court|trustee|codes office)\b", src, re.I):
                    p_n += 1
                    aid = asset("Page", "P", p_n, _fill(src, v), "you (a real screenshot at 2x, dated)", "png",
                                "partial blur on anything private; a public office page usually has none")
                    mode, sees = "Screen", "Page %s: %s (real screen)" % (aid, _fill(src, v))
                else:
                    sees = "You (say it on camera; the source goes in the description)"
            elif s["key"] == "ask" and ln is s["lines"][0]:
                s_n += 1
                aid = asset("Motion", "S", s_n, "call or text card with the business phone", "editor", "mov",
                            "the business number only")
                sees = "You, then Motion %s: the call or text card" % aid
            rows.append({"n": n, "section": s["name"], "line": ln["line"], "mode": mode, "sees": sees})
    for i, b in enumerate(t.get("broll") or [], 1):
        assets.append({"id": "V%d" % i, "kind": "Footage", "what": b, "maker": "you",
                       "file": "V%d_%s.mp4" % (i, ytmeta.slug(b)[:30]), "status": "needed",
                       "privacy": "no house numbers, plates, street signs or neighbors in frame"})
    return rows, assets


def _shot_list(t: dict, v: dict) -> list[str]:
    return [
        "A-roll: one camera at 4K, medium framing, a plain shirt with no text, the background a stop darker than "
        "your face, one light behind you.",
        "Audio: speech peaking between -12 and -6 dBFS; record 30 seconds of room tone at the end.",
        "Say each section's first line again if you stumble; say 'cut' and restart the line.",
        "Screens: capture every page in the run of show at 2x before you film, and note the date of each capture.",
        "B-roll: %s." % "; ".join(t.get("broll") or ["a street of houses with the numbers out of frame"]),
        "Shoot two extra takes of the opening line; it is also the first second of a Short.",
    ]


def plan_ground(plan: dict) -> str:
    """What a drafted line about this video may rest on: the spoken lines (step names without their numbers),
    the facts to source, and the template's paragraph. Nothing with a row number or a time in it, so a drafted
    number the plan never says cannot pass as grounded."""
    lines = []
    for s in plan.get("outline") or []:
        for ln in s["lines"]:
            lines.append(ln.get("step_name") or ln["line"])
    lines += ["%s %s" % (f["fact"], f["source"]) for f in plan.get("figures") or []]
    lines.append(plan.get("summary") or "")
    return " ".join(lines)


def video_markdown(plan: dict) -> str:
    out = ["# %s" % plan["titles"][0], "",
           "About %d minutes (%d spoken words). Topic: %s. Place: %s." % (plan["minutes"], plan["words"],
                                                                          plan["subject"], plan["place"]), ""]
    for n in plan.get("care_notes") or []:
        out.append("> Care: %s" % n)
    out += ["", "## Outline", ""]
    for s in plan["outline"]:
        out.append("### %s (%s, about %d words)" % (s["name"], ytmeta.chapters_block([(s["start_s"], "")]).strip(),
                                                     s["words"]))
        for ln in s["lines"]:
            out.append("- %s" % ln["line"])
        out.append("")
    out += ["## Figures (every one needs its source before it is said)", ""]
    for i, f in enumerate(plan["figures"], 1):
        out.append("%d. %s. Source: %s." % (i, textrules.sentence_case(f["fact"]), f["source"]))
    out += ["", "## Run of show, table 1", "", "| # | Section | Line | Camera or Screen | What viewers see |",
            "|---|---|---|---|---|"]
    for r in plan["run_of_show"]:
        out.append("| %d | %s | %s | %s | %s |" % (r["n"], r["section"], r["line"].replace("|", "/"), r["mode"],
                                                  r["sees"].replace("|", "/")))
    out += ["", "## Run of show, table 2: assets", "", "| Id | Kind | What | Maker | File | Status | Privacy |",
            "|---|---|---|---|---|---|---|"]
    for a in plan["assets"]:
        out.append("| %s | %s | %s | %s | %s | %s | %s |" % (a["id"], a["kind"], a["what"].replace("|", "/"),
                                                             a["maker"], a["file"], a["status"], a["privacy"]))
    out += ["", "## Shot list", ""] + ["- %s" % s for s in plan["shot_list"]]
    out += ["", "## Packaging", "", "Titles (pick one, keep two as alternates):"]
    out += ["%d. %s" % (i, x) for i, x in enumerate(plan["titles"], 1)]
    out += ["", "Description:", "", "```", plan["description"], "```", "", "Tags: %s" % ", ".join(plan["tags"]), "",
            "Thumbnail: %s. Face: %s. Device: %s." % (plan["thumbnail"].get("text") or "pick from the options",
                                                    plan["thumbnail"]["face"], plan["thumbnail"]["device"]),
            "Thumbnail rules: %s." % "; ".join(plan["thumbnail"]["rules"]), "", "## Shorts it should yield", ""]
    for s in plan["shorts"]:
        out.append("- %s (payoff: %s)" % (s["hook"], s["payoff"]))
    out += ["", "## Privacy", ""] + ["- %s" % p for p in plan["privacy"]]
    out += ["", "## Needs a person", "", ", ".join(plan["needs_a_person"]) + "."]
    if plan.get("checks"):
        out += ["", "## Checks", ""] + ["- %s" % c for c in plan["checks"]]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------- transcripts: captions to packaging
SBV_TS = re.compile(r"^(\d+):(\d{2}):(\d{2})\.(\d{3}),(\d+):(\d{2}):(\d{2})\.(\d{3})$")
PANEL_TS = re.compile(r"^(?:(\d{1,2}):)?(\d{1,2}):(\d{2})$")
LEAD_FILLER = re.compile(r"^(?:(?:so|and|okay|ok|alright|all right|now|well|um|uh|right|yeah)\b[,.]?\s*)+", re.I)


def parse_captions(text: str) -> tuple[list, str]:
    """(cues, plain transcript) from SRT or WebVTT (cutplan.parse), YouTube's SBV, the transcript panel's
    copied text (a time on its own line, then the words), or plain text (no cues, the words only)."""
    t = str(text or "").replace("\r\n", "\n").replace("\r", "\n").lstrip(chr(0xFEFF))
    if "-->" in t:
        cues = cutplan.parse(t)
        return cues, transcript_text(cues)
    lines = [ln.strip() for ln in t.split("\n")]
    if any(SBV_TS.match(ln) for ln in lines[:40]):
        cues, cur = [], None
        for ln in lines:
            m = SBV_TS.match(ln)
            if m:
                g = [int(x) for x in m.groups()]
                cur = cutplan.Cue(g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000.0,
                                  g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000.0, "")
                cues.append(cur)
            elif ln and cur is not None:
                cur.text = (cur.text + " " + ln).strip()
        cues = [c for c in cues if c.text and c.end > c.start]
        return cues, transcript_text(cues)
    stamps = [i for i, ln in enumerate(lines) if PANEL_TS.match(ln)]
    if len(stamps) >= 3:
        cues = []
        for k, i in enumerate(stamps):
            m = PANEL_TS.match(lines[i])
            h, mi, s = int(m.group(1) or 0), int(m.group(2)), int(m.group(3))
            start = h * 3600 + mi * 60 + s
            nxt = stamps[k + 1] if k + 1 < len(stamps) else len(lines)
            body = " ".join(x for x in lines[i + 1:nxt] if x)
            if body:
                cues.append(cutplan.Cue(float(start), 0.0, body))
        for k, c in enumerate(cues):
            c.end = cues[k + 1].start if k + 1 < len(cues) else c.start + max(2.0, word_count(c.text) / 2.5)
            if c.end <= c.start:
                c.end = c.start + 1.0
        return cues, transcript_text(cues)
    return [], " ".join(t.split())


def transcript_text(cues: list) -> str:
    return " ".join(c.text for c in cues or []).strip()


def place_counts(text: str, profile: dict) -> list[tuple[str, int]]:
    """How often each service-area place is said, most first (a county said bare counts as the county)."""
    low = " %s " % str(text or "").lower()
    counts: dict[str, int] = {}
    taken: list[tuple[int, int]] = []
    for name, disp in _match_names(places_of(profile)):
        for m in re.finditer(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(name), low):
            if any(a <= m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            counts[disp] = counts.get(disp, 0) + 1
    return sorted(counts.items(), key=lambda kv: -kv[1])


SMALL_WORDS = {"a", "an", "the", "of", "in", "to", "and", "or", "for", "with", "about", "is", "are", "that", "so",
               "but", "on", "at", "your", "you", "we", "it", "this", "if", "be", "by", "as", "from"}


def _chapter_name(text: str, n: int) -> str:
    s = LEAD_FILLER.sub("", " ".join(str(text or "").split())).strip()
    s = re.sub(r"\b(um+|uh+)\b[,]?\s*", "", s, flags=re.I)
    words = re.split(r"(?<=[,.;:?!])\s+", s)[0].split()[:7]
    while len(words) > 2 and re.sub(r"[^a-z']", "", words[-1].lower()) in SMALL_WORDS:
        words.pop()
    name = re.sub(r"[^\w' :,]+$", "", " ".join(words)).strip(" ,:")
    name = textrules.sentence_case(name)
    if not name or textrules.common_problems(name) or blocks(name, "video_title"):
        return "Part %d" % n
    return name


def chapters_from_cues(cues: list, n: int | None = None, names: list[str] | None = None) -> list[tuple[float, str]]:
    """Chapters YouTube accepts (the first at 0:00, at least 3, each 10 seconds or more after the one before),
    cut at sentence starts near even splits of the talk. names (a drafted list, one per chapter) replace the
    first words of each part when each one passes the rules."""
    sents = cutplan.sentences(cues or [])
    if not sents:
        return []
    total = sents[-1].end
    if total < 45:
        return []
    k = n or max(3, min(8, int(round(total / 90.0))))
    starts = [0]
    for i in range(1, k):
        target = total * i / k
        best = min(range(len(sents)), key=lambda j: abs(sents[j].start - target))
        if sents[best].start - sents[starts[-1]].start >= 20 and total - sents[best].start >= 20 and best not in starts:
            starts.append(best)
    out: list[tuple[float, str]] = []
    for i, j in enumerate(starts):
        name = _chapter_name(sents[j].text, i + 1)
        if names and i < len(names):
            cand = _clean(names[i])[:60]
            if cand and not textrules.common_problems(cand) and not blocks(cand, "video_title"):
                name = textrules.sentence_case(cand)
        out.append((0.0 if i == 0 else round(sents[j].start, 1), name))
    seen: dict[str, int] = {}
    fixed = []
    for t_, name in out:
        seen[name] = seen.get(name, 0) + 1
        fixed.append((t_, name if seen[name] == 1 else "%s (%d)" % (name, seen[name])))
    return fixed if not ytmeta.check_chapters(fixed) else []


def segments(cues: list, chapters: list[tuple[float, str]]) -> list[str]:
    """The words said in each chapter, for a person or a model to name them by."""
    out = []
    for i, (t_, _) in enumerate(chapters):
        end = chapters[i + 1][0] if i + 1 < len(chapters) else float("inf")
        out.append(" ".join(c.text for c in cues if t_ - 0.01 <= c.start < end)[:1200])
    return out


def metadata_from_transcript(text, profile: dict, *, topic: str = "", link: str | None = None,
                             summary: str | None = None, chapter_names: list[str] | None = None) -> dict:
    """Packaging for a finished video from its captions or transcript: three place-led titles, a description led
    by a tracked link, chapters YouTube accepts (timed captions only), 10 to 15 tags and a thumbnail brief, every
    line checked. topic (optional) names what the video is about; else it is read from what was said."""
    cues, plain = (text, transcript_text(text)) if isinstance(text, list) else parse_captions(text)
    pl = places_of(profile)
    raw, place = split_place(topic, profile) if topic else ("", "")
    counts = place_counts(plain, profile)
    if not place:
        place = counts[0][0] if counts else ""
    bank = match_topic(topic) if topic else None
    bank = bank or match_topic(plain[:20000], strong_only=True)
    subject = _subject(raw, bank) if raw else (bank["subject"] if bank else "Selling a house")
    t = bank or _generic_topic(subject)
    if not place:
        place = default_place(pl, t["scope"])
    v = _vars(profile, place, pl)
    titles = ytmeta.titles(subject, place, pl["state"])
    chapters = chapters_from_cues(cues, names=chapter_names) if cues else []
    summ = _summary(t, subject, v)
    notes = []
    if summary:
        if blocks(summary, "social_post") or ungrounded_numbers(summary, plain + " " + summ):
            notes.append("the drafted description broke a rule or stated a number the video does not say, so the "
                         "template's paragraph stands")
        else:
            summ = _clean(summary)
    link = (v["site"] if link is None else link) or ""
    desc = ytmeta.description(summ, link, place, chapters or None, campaign=ytmeta.slug(subject)[:40])
    tags = _tags(t, subject, place, pl)
    thumb = ytmeta.thumbnail_brief(subject, place)
    thumb["device"] = t.get("device") or thumb["device"]
    thumb_text = _thumb_text(t, titles[0])
    meta = {"title": titles[0], "description": desc, "chapters": chapters if cues else None, "tags": tags,
            "thumbnail_text": thumb_text}
    checks = ["packaging: %s" % p for p in ytmeta.check(meta, place)]
    for i, title in enumerate(titles, 1):
        checks += findings(title, "video_title", label="title %d" % i)
    checks += findings(summ, "social_post", facts=facts_of(profile), label="description")
    if thumb_text:
        checks += findings(thumb_text, "video_title", label="thumbnail")
    checks += [c for i, (_, name) in enumerate(chapters, 1) for c in findings(name, "video_title", label="chapter %d" % i)]
    if not cues:
        notes.append("the transcript has no times, so there are no chapters; post the VTT or SRT for them")
    elif not chapters:
        notes.append("the video is too short for chapters (YouTube needs 3, each 10 seconds or more apart)")
    if not link:
        notes.append("business.site is not in the inbound profile, so the description has no tracked link yet")
    seconds = round(cues[-1].end, 1) if cues else 0.0
    return {"subject": subject, "place": place, "bank": t["id"] or None, "seconds": seconds,
            "places_said": counts[:5], "titles": titles, "summary": summ, "description": desc, "chapters": chapters,
            "tags": tags, "thumbnail": dict(thumb, text=thumb_text), "checks": checks, "notes": notes,
            "words": word_count(plain), "segments": segments(cues, chapters) if chapters else []}


def _sentences_in(text: str) -> list[str]:
    s = re.split(r"(?<=[.?!])\s+", " ".join(str(text or "").split()))
    out = []
    for x in s:
        x = LEAD_FILLER.sub("", x).strip()
        x = re.sub(r"\b(um+|uh+)\b[,]?\s*", "", x, flags=re.I).strip()
        if 6 <= word_count(x) <= 30:
            out.append(textrules.sentence_case(x))
    return out


def short_copy(clip_text: str, hook: str, place: str) -> dict:
    """Post copy for one Short, from the clip's own words: a lead of 125 characters or fewer, a body of 2 to 4
    sentences carrying the payoff, a YouTube title of 70 to 100 characters, 3 to 5 tags. Every number in it is
    one the clip says; a sentence that breaks a social post rule is left out."""
    sents = [s for s in _sentences_in(clip_text) if not blocks(s, "social_post")]
    body = sents[:2] + ["Questions about selling a house in %s? Call or text us." % place]
    lead = hook if len(hook) <= 125 else hook[:122].rsplit(" ", 1)[0]
    title = "%s in %s" % (hook.rstrip("?.! "), place)
    if len(title) < 70:
        title += ": what to know before you sell"
    title = title[:100]
    tags = ["sell house %s" % place.lower(), "%s home sellers" % place.lower(), "selling a house", "cash home buyer"]
    out = {"lead": lead, "body": " ".join(body), "youtube_title": title, "tags": tags}
    out["checks"] = findings(out["lead"] + " " + out["body"], "social_post", label="copy") + \
        findings(out["youtube_title"], "video_title", label="title")
    out["ungrounded"] = ungrounded_numbers(out["lead"] + " " + out["body"], clip_text)
    return out


def shorts_from_cues(cues: list, profile: dict, *, top: int = 6, place: str = "") -> dict:
    """The Shorts in a long video or a recorded call, on paper: self-contained 25 to 60 second windows with a hook
    and a payoff, in and out times, a hook card, captions re-timed for each clip (four words a card, organic
    style) and checked, post copy, and the filler cuts an editor may make."""
    pl = places_of(profile)
    plain = transcript_text(cues)
    if not place:
        counts = place_counts(plain, profile)
        place = counts[0][0] if counts else default_place(pl, "city")
    names = [n for n, _ in _match_names(pl)]
    cands = cutplan.candidates(cues, places=names, min_s=25, max_s=60, top=max(1, int(top)))
    ws = cutplan.words(cues)
    clips = []
    for i, c in enumerate(cands, 1):
        clip_text = " ".join(w for s, e, w in ws if s >= c["start"] - 0.01 and e <= c["end"] + 0.01)
        caps = cutplan.srt(cues, c["start"], c["end"], per_card=4)
        hook = textrules.sentence_case(_clean(c["hook_card"]))
        hook_checks = _hook_ok(hook)
        if hook_checks:
            alt = next((s for s in _sentences_in(clip_text) if not _hook_ok(s)), "")
            if alt:
                hook, hook_checks = alt, []
        clips.append({"n": i, "start": c["start"], "end": c["end"], "seconds": c["seconds"], "score": c["score"],
                      "why": c["why"], "opening": c["opening"], "hook": hook, "hook_checks": hook_checks,
                      "srt": caps, "srt_problems": cutplan.check_srt(caps), "text": clip_text,
                      "copy": short_copy(clip_text, hook, place)})
    fillers = cutplan.filler_cuts(cues)
    return {"place": place, "seconds": round(cues[-1].end, 1) if cues else 0.0, "clips": clips, "fillers": fillers,
            "fillers_certain": sum(1 for f in fillers if f["certain"])}


def stamp(seconds: float) -> str:
    s = int(round(float(seconds or 0)))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return ("%d:%02d:%02d" % (h, m, sec)) if h else ("%d:%02d" % (m, sec))


# ---------------------------------------------------------------------- a past seller's story
ATTEST = re.compile(r"\b(signed|written|in writing|by email|by text|form|release)\b[^.]{0,60}?\b(permission|consent|"
                    r"release|ok|okay)\b|\b(permission|consent|release)\b[^.]{0,60}?\b(signed|in writing|on file|by "
                    r"email|by text)\b", re.I)
NEGATION = re.compile(r"\b(not|no|never|hasn'?t|haven'?t|didn'?t|doesn'?t|without|waiting|pending|asked for|will ask)\b",
                      re.I)


def attested(text: str) -> str:
    """The sentence in which a person says the seller's written permission is on file, or ''. A sentence that
    negates it ('has not signed the permission form yet') never counts."""
    for sent in re.split(r"(?<=[.!?;])\s+|\n+", str(text or "")):
        if ATTEST.search(sent) and not NEGATION.search(sent):
            return sent.strip()
    return ""


def clean_first(name: str) -> str:
    """A first name a story may print: the first real word (an initial is not a name), in title case."""
    for tok in re.split(r"\s+", str(name or "").strip()):
        tok = re.sub(r"[^A-Za-z'\-]", "", tok)
        if len(tok.replace("'", "").replace("-", "")) >= 2:
            return tok[:1].upper() + tok[1:].lower()
    return ""


def consent_request(first: str, business: str) -> str:
    """The note a person sends a past seller to ask for written permission (one question, no link)."""
    who = first or "there"
    return ("Hi %s, it was good working with you on the sale. Would it be OK if %s shared a short story about it on "
            "our Google profile and website? We would use your first name and your town only, never your street, "
            "the price, or anything personal. A quick reply saying yes in writing is all we need." % (who, business))


def _consent(consent) -> dict:
    if isinstance(consent, dict):
        ok = bool(consent.get("written") if "written" in consent else consent.get("ok"))
        return {"ok": ok, "source": str(consent.get("source") or ""), "covers": list(consent.get("covers") or [])}
    if isinstance(consent, str):
        return {"ok": bool(consent.strip()), "source": consent.strip(), "covers": []}
    return {"ok": bool(consent), "source": "given" if consent else "", "covers": []}


def _story_ok(text: str, first: str, town: str, record: dict, ground: str, business: str = "") -> list[str]:
    """Why a story line may not run in public (empty when it may)."""
    out = []
    for ch in ("gbp_post", "social_post"):
        out += ["%s: %s" % (ch, f) for f in blocks(text, ch)]
    owner = record.get("owner") or {}
    a = record.get("address") or {}
    last = str(owner.get("last_name") or "").strip()
    if last and len(last) > 1 and re.search(r"\b%s\b" % re.escape(last), text, re.I):
        out.append("it names the seller's last name")
    street = str(a.get("street") or "")
    # A street word that is also in the business's name or the town is not a give-away on its own.
    known = {w.lower() for w in re.findall(r"[A-Za-z]+", "%s %s" % (business, town))}
    for w in re.findall(r"[A-Za-z]{4,}", street):
        if w.lower() not in known and w.lower() not in ("street", "road", "drive", "lane", "court", "avenue", "place",
                                                       "circle", "trail", "north", "south", "east", "west", "pike",
                                                       "highway") and re.search(r"\b%s\b" % re.escape(w), text, re.I):
            out.append("it names the street")
            break
    house = re.match(r"\s*(\d{1,6})\s+([A-Za-z]+)", street)
    if house and re.search(r"\b%s\s+%s\b" % (house.group(1), re.escape(house.group(2))), text, re.I):
        out.append("it carries the house number")
    if ungrounded_numbers(text, ground):
        out.append("it states a number the deal file does not (%s)" % ", ".join(ungrounded_numbers(text, ground)[:3]))
    return out


def case_study(record: dict, consent, profile: dict, *, days: int | None = None, quote: str = "",
               text: str | None = None) -> dict:
    """A past seller's story from the closed deal's record, only with their written permission: first name and town,
    never the street, the price or why they sold. Every line passes compliance for a Business Profile post and a
    social post; a line that does not is dropped and named. text (a drafted story) replaces the template's lines when
    it passes the same rules and names the first name and the town."""
    c = _consent(consent)
    v = _vars(profile, "", None)
    owner = (record or {}).get("owner") or {}
    first = clean_first(owner.get("first_name") or "")
    if not c["ok"]:
        return {"ok": False, "refused": "there is no written permission from the seller on file, so no story is "
                                        "written; a testimonial needs it before anything is drafted",
                "ask": consent_request(first, v["business"]), "consent": c}
    if not first:
        why = "the owner of record is a company or carries no first name" if owner.get("company") or not owner else \
            "the record's first name is only an initial"
        return {"ok": False, "refused": "%s; a story needs the seller's own first name, given with their permission" % why,
                "ask": consent_request("", v["business"]), "consent": c}
    town = str(((record or {}).get("address") or {}).get("city") or "").strip()
    ground = " ".join(str(x) for x in (days or "", quote or ""))
    lines, needs, dropped = [], [], []
    opening = ("%s sold a house in %s to %s." % (first, town, v["business"])) if town else \
        "%s sold a house to %s." % (first, v["business"])
    lines.append(opening)
    if not town:
        needs.append("the town: the record has no city")
    if days:
        lines.append("It took %d days from the first call to closing." % int(days))
    else:
        needs.append("the timeline: days from the first call to closing, from the deal file")
    biz = v["business"]
    q = _clean(quote).strip(' "')
    if q:
        why = _story_ok('"%s"' % q, first, town, record, ground, biz)
        if why:
            dropped.append({"line": q, "why": "; ".join(why)})
        else:
            lines.append('"%s"' % q)
    else:
        needs.append("%s's own words, from the permission note or a call, with their OK" % first)
    if town:
        lines.append("If you are thinking about selling a house in %s, we would be glad to talk." % town)
    kept = []
    for ln in lines:
        why = _story_ok(ln, first, town, record, ground, biz)
        if why:
            dropped.append({"line": ln, "why": "; ".join(why)})
        else:
            kept.append(ln)
    if opening not in kept:
        return {"ok": False, "consent": c, "ask": "",
                "refused": "the story's opening line could not pass the public rules (%s), and a story that does "
                           "not name the seller and the town is not written" % next(
                               (d["why"] for d in dropped if d["line"] == opening), "a rule")}
    source = "template"
    notes = []
    if text:
        t = _clean(text)
        why = _story_ok(t, first, town, record, ground, biz)
        if not re.search(r"\b%s\b" % re.escape(first), t):
            why.append("it does not name %s" % first)
        if town and not re.search(r"\b%s\b" % re.escape(town), t, re.I):
            why.append("it does not name %s" % town)
        if len(t) > compliance.LIMITS["gbp_post"]:
            why.append("it runs over the Business Profile post limit")
        if why:
            notes.append("the drafted story was set aside: %s" % "; ".join(why))
        else:
            kept, source = [t], "model"
    post = " ".join(kept)
    page = ('"%s"\n%s, %s' % (q, first, town)) if q and q not in [d["line"] for d in dropped] and town else ""
    checks = findings(post, "gbp_post", label="post") + findings(post, "social_post", label="social")
    if page:
        checks += findings(page, "testimonial", label="page")
    return {"ok": True, "first_name": first, "town": town, "lines": kept, "post": post, "social": post,
            "page_block": page, "source": source, "checks": checks, "dropped": dropped, "needs": needs, "notes": notes,
            "consent": c, "rules": [
                "First name and town only; never the street, the house number, the price or why they sold.",
                "Keep the signed permission on file; it covers only the uses it names.",
                "An ad needs permission that names ads; check the platform's testimonial rules before one runs.",
                "A Business Profile post uses the call button, never a phone number or a link in the text."]}


# ---------------------------------------------------------------------- question-led pages
# Every H2 on a page is a question a seller asks, with a two-sentence answer directly under it (the answer a skimming
# reader or an AI answer lifts), detail after. For a bank topic the answer is the step's two anchor lines; where those
# are not two whole sentences, STEP_Q restates the same points as two sentences (no new claim, no number). A custom
# topic's answers stay the skeleton's bracketed prompts for the speaker. One table only where the topic is a
# comparison (TABLES), restating the bank, never adding a figure. A first-hand story the business has not given is
# the visible STORY_SLOT, never written for it.
STORY_SLOT = "[A real closing story from the owner goes here]"
LOCAL_Q = "What is different in {place}?"
PROCESS_Q = "How does a sale with us work?"
PROCESS_ANSWER = ("You tell us about the house, we see it once as it is, and the offer comes in writing with how it "
                  "was worked out. If you take it, a title company or closing attorney handles the closing on a date "
                  "that works for you.")
HONEST_Q = "What is the catch?"
FAQ_Q = "What else do people ask?"
STEP_Q: dict[str, list[tuple[str, str]]] = {
    "probate": [("Who can sell a house in probate?", ""), ("How is the estate opened?", ""),
                ("Can the house sell while the estate is open?",
                 "Some sales need the court's approval and some do not, and the will and state law decide which. "
                 "Ask the estate's attorney which rule applies before anyone signs."),
                ("Who signs at closing?", "")],
    "inherited": [("How does the title pass?", ""), ("Who has to sign the sale?", ""),
                  ("What about the things in the house?", ""), ("Are there taxes on the sale?", "")],
    "as_is": [("What does selling as-is mean?", ""), ("Which repairs are worth doing?", ""),
              ("How does a buyer price the repairs?", ""), ("What happens at the walkthrough?", "")],
    "cash_offer": [("Where does a cash offer start?", ""), ("How are the repairs counted?", ""),
                   ("What costs does the buyer take out?",
                    "A buyer pays to hold the house, to close twice, and to resell it. These costs are real, and an "
                    "honest buyer will name them."),
                   ("How is the final number reached?",
                    "What is left after the repairs and the buyer's costs is the offer, which is why it is usually "
                    "less than a listing might bring. What you get in return is speed, certainty and no repairs.")],
    "timeline": [("How long does a listing take?",
                  "A listing means getting the house ready, showings, offers, and then the buyer's loan. The loan "
                  "and the appraisal take the most time."),
                 ("How long does a cash sale take?",
                  "A cash sale is a walkthrough, a written offer, and then the title work. With no loan to wait on, "
                  "closing depends on the title work."),
                 ("What slows a sale down?",
                  "Title problems, an open estate, or a lien can slow a sale down. Each one can be fixed, but it adds "
                  "time."),
                 ("Can I pick my closing date?", "")],
    "sell_vs_list": [("When does listing make more sense?",
                      "Listing makes more sense when the house is in good shape and you have time. A good agent can "
                      "often get more money on the open market."),
                     ("When does a cash sale make more sense?",
                      "A cash sale makes sense when the house needs work or you need a sure date. There are no "
                      "repairs, no showings, and no waiting on a buyer's loan."),
                     ("How do I compare two offers fairly?", ""), ("What should I ask a buyer or an agent?", "")],
    "tenants": [("Does a sale end the lease?",
                 "A sale does not end a lease, because the new owner takes it over. Check what notice the lease asks "
                 "for before anyone visits."),
                ("How does a walkthrough work with tenants?", ""), ("What happens to deposits and rent?", ""),
                ("Who buys a rental with tenants in it?", "")],
    "closing_costs": [("What are a seller's closing costs?", ""), ("Who pays which costs?", ""),
                      ("Will a cash buyer pay the closing costs?", ""), ("What is the settlement statement?", "")],
    "process": [("What happens first?",
                 "It starts with a few questions about the house and your timing. There is no pressure, and no need "
                 "to have anything ready."),
                ("Does the house need cleaning or repairs first?",
                 "No cleaning or repairs are needed first. The buyer visits once to see the house as it is."),
                ("How does the offer come?", ""), ("Who handles the closing?", "")],
    "liens": [("Where do the liens on a house show up?", ""), ("How is a lien paid when a house sells?", ""),
              ("What if more is owed than the house is worth?", ""), ("What about judgments and code liens?", "")],
    "relocation": [("Should the sale or the move come first?", ""), ("Can a sale close from out of town?", ""),
                   ("What about things left in the house?", ""), ("How is an empty house kept safe?", "")],
    "scams": [("How do I look up a home buying company?", ""), ("What should I look for in the reviews?", ""),
              ("Should I ever pay a fee for an offer?", ""), ("Who should hold the money?", "")],
    "divorce": [("Who has to sign the sale?", ""), ("Does the court have a say in the sale?", ""),
                ("How is the money split?", ""), ("How can the sale stay calm?", "")],
    "foreclosure": [("What starts a foreclosure?", ""), ("Where is a foreclosure sale posted?", ""),
                    ("What choices are there before the sale?", ""), ("What happens at the sale?", "")],
    "belongings": [("What should come out of the house first?",
                    "Take the papers, photos, keepsakes, and anything with a name on it. Do this before anyone else "
                    "comes through."),
                   ("Where can the rest go?", ""), ("Can things be left for the buyer?", ""),
                   ("What is the last check before closing?", "")],
}
GENERIC_Q = [("What should a seller know first?", ""), ("Where does a seller start?", ""),
             ("What comes next, and who helps?", ""), ("What trips sellers up?", "")]
TABLES: dict[str, dict] = {
    "sell_vs_list": {"after": 1, "title": "A cash sale and a listing, side by side",
                     "head": ["", "Selling to a cash buyer", "Listing with an agent"],
                     "rows": [["Repairs", "None, the house sells as it is", "Small fixes that help a listing can pay off"],
                              ["Showings", "One walkthrough", "Showings until an offer comes"],
                              ["The buyer's loan", "None to wait on", "The loan and the appraisal take the most time"],
                              ["Agent commissions", "None when no agent is involved", "Paid when there is an agent"],
                              ["Price", "Usually less than a listing might bring", "Often more on the open market"],
                              ["Closing date", "Often when you are ready", "After the loan and the appraisal"]]},
    "timeline": {"after": 1, "title": "What each kind of sale waits on",
                 "head": ["", "Listing with an agent", "Selling for cash"],
                 "rows": [["Getting ready", "Repairs, cleaning and showings", "A walkthrough, with no cleaning first"],
                          ["The offer", "Offers, then the buyer's loan", "A written offer"],
                          ["What takes longest", "The loan and the appraisal", "The title work"],
                          ["Closing date", "After the loan and the appraisal", "Often when you are ready"]]},
    "closing_costs": {"after": 0, "title": "The usual costs and where to check them",
                      "head": ["Cost", "When it applies", "Where to check"],
                      "rows": [["Title work", "Usually", "The settlement statement"],
                               ["Recording fees", "Usually", "The settlement statement"],
                               ["The state's transfer tax", "Usually", "The settlement statement"],
                               ["Agent commissions", "Only when there is an agent", "The listing agreement"],
                               ["Costs a cash buyer covers", "Only when the contract says so", "The contract"]]},
}
SENTENCE_END = re.compile(r"[.!?](?=\s+[A-Z\[]|\s*$)")


def sentence_count(text: str) -> int:
    """How many sentences a short answer holds (a period, question mark or exclamation point that ends the text or
    is followed by a capital)."""
    return len(SENTENCE_END.findall(str(text or "").strip()))


def _as_question(name: str) -> str:
    n = str(name or "").strip().rstrip(".")
    return n if n.endswith("?") else "What about %s?" % (n[:1].lower() + n[1:])


def page_questions(t: dict, v: dict) -> list[tuple[str, str]]:
    """(question, two-sentence answer) for each of a topic's steps, filled for the place."""
    qs = STEP_Q.get(str(t.get("id") or "")) or (GENERIC_Q if not t.get("id") else [])
    out = []
    for i, (name, anchors) in enumerate(t["steps"]):
        q, a = qs[i] if i < len(qs) else (_as_question(name), "")
        out.append((_fill(q, v), _fill(a, v) if a else " ".join(_fill(x, v) for x in anchors)))
    return out


def _table(tid: str) -> dict | None:
    tb = TABLES.get(tid)
    return {"after": int(tb["after"]), "title": tb["title"], "head": list(tb["head"]),
            "rows": [list(r) for r in tb["rows"]]} if tb else None


def table_lines(table: dict | None) -> list[str]:
    """A table as plain lines (the words the copy rules and the doorway check read)."""
    if not table:
        return []
    out = [table["title"]]
    head = table["head"]
    for r in table["rows"]:
        out += ["%s, %s: %s" % (r[0], h[:1].lower() + h[1:], c) for h, c in zip(head[1:], r[1:])]
    return out


# ---------------------------------------------------------------------- a local page, held to the doorway rule
AREA_ASK = re.compile(r"^(?:(?:an? )?(?:area|city|town|county|location|local|landing)(?: page)?|we buy houses|"
                      r"sell (?:my|your|a) (?:house|home)(?: fast)?|cash home buyers?|home buyers?|"
                      r"page(?: for)?|)$", re.I)


def _page_kind(topic: str, profile: dict) -> tuple[str, dict | None, str, str]:
    """(kind, bank or skeleton topic, the page's id, place): an area page ('we buy houses in Maryville') or a
    situation page (a bank topic, or a skeleton for one outside the bank)."""
    pl = places_of(profile)
    raw, place = split_place(topic, profile)
    if AREA_ASK.match(raw.strip().strip("?.!").lower()):
        kind, t, pid = "area", None, "area"
    else:
        kind = "situation"
        bank = match_topic(topic)
        t = bank or _generic_topic(_subject(raw, None))
        pid = bank["id"] if bank else "custom:%s" % ytmeta.slug(t["subject"])
    if not place:
        place = default_place(pl, (t or {}).get("scope", "city"))
    return kind, t, pid, place


def page_key(topic: str, profile: dict) -> tuple[str, str]:
    """(the page's id, its place): the same page asked for twice has the same key, so a re-draft replaces the
    earlier draft instead of being refused against it."""
    _, _, pid, place = _page_kind(topic, profile)
    return pid, place


def _page_parts(kind: str, t: dict | None, raw: str, v: dict, pl: dict, notes: list[str], prose: dict,
                story: str = "") -> dict:
    place = v["place"]
    table = None
    if kind == "area":
        h1 = "Sell your house in %s as-is" % place
        sub = "A local home buyer in %s. No repairs, no showings, and an offer costs nothing." % place
        intro = ("%s buys houses in %s and nearby. Here is how a sale with us works, what is different about selling "
                 "in %s, and the questions people ask most." % (v["business"], place, place))
        steps = [(PROCESS_Q, [PROCESS_ANSWER] + ["%d. %s: %s" % (i, a, b) for i, (a, b) in
                                                 enumerate(PROCESS_STEPS, 1)])]
        local = [(_fill(f, v), _fill(s, v)) for f, s in [
            ("the county offices a seller deals with in {place} (the deed and the property tax)",
             "the county Register of Deeds and trustee web pages"),
            ("common repairs you see in older houses in {place}", "your own walkthroughs"),
            ("how long a sale with you usually takes in {place}", "your own closed deals (only what is true for us)"),
            ("the neighborhoods or ZIP codes you buy in most in {place}", "your own closed deals")]]
        faq = list(GENERIC_FAQ) + [("How long does a sale take?", "It depends on the title work. Ask us for our usual "
                                                                  "timeline in %s." % place)]
        name = "Sell your house in %s" % place
    else:
        h1 = _fill(t["page_h1"], v)
        sub = "A plain guide for %s from %s, %s." % (place, v["business"], v["brand"])
        intro = _fill(t["page_intro"], v)
        steps = [(q, [a]) for q, a in page_questions(t, v)]
        table = _table(str(t.get("id") or ""))
        local = [(_fill(f, v), _fill(s, v)) for f, s in t["local"]]
        faq = [(q, a) for q, a in t["objections"]] + GENERIC_FAQ[:2]
        name = h1
    if prose.get("intro"):
        intro = prose["intro"]
    hoods = [h for h in pl["neighborhoods"] if kind == "area" and place.lower() == pl["base_city"].lower()]
    seen, uniq = set(), []
    for q, a in faq:  # one entry a question and an answer (a topic's own objection may repeat a generic one)
        if q.lower() not in seen and a.lower() not in seen:
            seen.update((q.lower(), a.lower()))
            uniq.append((q, a))
    return {"kind": kind, "h1": h1, "subhead": sub, "intro": intro, "steps": steps, "local": local, "notes": notes,
            "hoods": hoods, "honest": HONEST, "process": PROCESS_STEPS if kind != "area" else [], "faq": uniq,
            "cta": CTA_LABEL, "footer": "%s. Equal Housing Opportunity." % v["business"], "name": name, "place": place,
            "table": table, "story": _clean(story), "local_q": _fill(LOCAL_Q, v), "process_q": PROCESS_Q,
            "process_answer": PROCESS_ANSWER, "honest_q": HONEST_Q, "faq_q": FAQ_Q}


def _story_line(page: dict) -> str:
    return page.get("story") or STORY_SLOT


def _sections(page: dict) -> list[dict]:
    """The page body as H2 sections in reading order, each {"q": the question, "answer": its two-sentence answer
    ('' when the section's lines are its answer), "lines": what follows, "ordered": a numbered list, "table": a
    table or None}. The one structure page_text, page_markdown and page_html all render."""
    out = []
    table = page.get("table")
    for i, (q, lines) in enumerate(page["steps"]):
        lines = list(lines)
        ordered = bool(lines) and all(re.match(r"\d+\. ", x) for x in lines[1:]) and len(lines) > 1
        out.append({"q": q, "answer": lines[0] if lines else "", "lines": lines[1:], "ordered": ordered,
                    "table": table if table and table.get("after") == i else None})
    # The local answer is the first two facts a person gave; until then the slots are the answer still to write.
    notes = list(page.get("notes") or [])
    local = notes[2:] + [SLOT % (f, s) for f, s in page["local"]]
    if page.get("hoods"):
        local.append("We buy houses across %s, including %s." % (page["place"], ", ".join(page["hoods"])))
    out.append({"q": page.get("local_q") or "In %s" % page["place"], "answer": " ".join(notes[:2]), "lines": local,
                "ordered": False, "table": None})
    if page.get("process"):
        out.append({"q": page.get("process_q") or PROCESS_Q, "answer": page.get("process_answer") or PROCESS_ANSWER,
                    "lines": [], "ordered": False, "table": None})
    out[-1]["story"] = _story_line(page)
    return out


def page_text(page: dict) -> str:
    """The page's visible words, in reading order (what the doorway check and the copy rules read)."""
    out = [page["h1"], page["subhead"], page["intro"]]
    for sec in _sections(page):
        out += [sec["q"], sec["answer"]] + sec["lines"] + table_lines(sec["table"])
        if sec.get("story"):
            out.append(sec["story"])
    out += [page.get("honest_q") or HONEST_Q, page["honest"], page.get("faq_q") or FAQ_Q]
    for q, a in page["faq"]:
        out += [q, a]
    out += [page["cta"], page["footer"]]
    return "\n".join(x for x in out if x)


def _md_table(table: dict) -> list[str]:
    head = table["head"]
    cells = lambda r: "| %s |" % " | ".join(str(c).replace("|", "/") for c in r)  # noqa: E731
    return ["**%s**" % table["title"], "", cells(head), "|%s|" % "|".join(" --- " for _ in head)] + \
        [cells(r) for r in table["rows"]] + [""]


def page_markdown(page: dict) -> str:
    out = ["# %s" % page["h1"], "", page["subhead"], "", page["intro"], ""]
    for sec in _sections(page):
        out += ["## %s" % sec["q"], ""]
        if sec["answer"]:
            out += [sec["answer"], ""]
        if sec["lines"]:
            out += [x if sec["ordered"] else "- %s" % x for x in sec["lines"]] + [""]
        if sec["table"]:
            out += _md_table(sec["table"])
        if sec.get("story"):
            out += ["_%s_" % sec["story"], ""]
    out += ["## %s" % (page.get("honest_q") or HONEST_Q), "", page["honest"], "",
            "## %s" % (page.get("faq_q") or FAQ_Q), ""]
    for q, a in page["faq"]:
        out += ["**%s**" % q, "", a, ""]
    out += ["[%s](#offer)" % page["cta"], "", "---", "", page["footer"]]
    return "\n".join(out) + "\n"


def page_html(page: dict, schema_nodes: list[dict]) -> str:
    e = html.escape
    out = ["<!-- Draft for a person to review and publish. Fill every [local fact] and the closing story placeholder "
           "first. -->", "<h1>%s</h1>" % e(page["h1"]), "<p>%s</p>" % e(page["subhead"]), "<p>%s</p>" % e(page["intro"])]
    for sec in _sections(page):
        out.append("<h2>%s</h2>" % e(sec["q"]))
        if sec["answer"]:
            out.append("<p>%s</p>" % e(sec["answer"]))
        if sec["lines"] and sec["ordered"]:
            out.append("<ol>%s</ol>" % "".join("<li>%s</li>" % e(re.sub(r"^\d+\. ", "", x)) for x in sec["lines"]))
        elif sec["lines"]:
            out.append("<ul>%s</ul>" % "".join("<li>%s</li>" % e(x) for x in sec["lines"]))
        tb = sec["table"]
        if tb:
            out.append("<table><caption>%s</caption><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (
                e(tb["title"]), "".join("<th>%s</th>" % e(h) for h in tb["head"]),
                "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % e(c) for c in r) for r in tb["rows"])))
        if sec.get("story"):
            out.append("<p><em>%s</em></p>" % e(sec["story"]))
    out += ["<h2>%s</h2>" % e(page.get("honest_q") or HONEST_Q), "<p>%s</p>" % e(page["honest"]),
            "<h2>%s</h2>" % e(page.get("faq_q") or FAQ_Q)]
    for q, a in page["faq"]:
        out += ["<h3>%s</h3>" % e(q), "<p>%s</p>" % e(a)]
    out += ['<p><a href="#offer">%s</a></p>' % e(page["cta"]), "<footer><p>%s</p></footer>" % e(page["footer"])]
    out += [schema_ld.script_tag(n) for n in schema_nodes]
    return "\n".join(out) + "\n"


def review_page(text: str, place: str, profile: dict, existing: dict | None = None, *, key: str = "this draft",
                threshold: float = pagecheck.DOORWAY) -> dict:
    """The doorway verdict for one new page against the pages that already exist (the live site's pages and
    earlier drafts). Refused when it reads as one of them with the place swapped, or as the same page twice;
    otherwise it says how much local substance it carries and how many local fact slots are still empty."""
    pl = places_of(profile)
    places = sorted({d for _, d in _match_names(pl)} | {place} | {c.replace(" County", "") for c in pl["counties"]},
                    key=len, reverse=True)
    pages = {k: str(t or "") for k, t in (existing or {}).items() if str(t or "").strip()}
    pages[key] = text
    dups = [d for d in pagecheck.near_duplicates(pages, places, threshold) if key in (d["a"], d["b"])]
    shared = None
    for k, t in pages.items():
        f = pagecheck.local_facts(t, places)
        keys = set(f["places"]) | set(f["process_terms"])
        shared = keys if shared is None else shared & keys
    facts = pagecheck.local_facts(text, places, shared if len(pages) > 1 else set())
    slots = len(SLOT_RX.findall(text))
    words = len(pagecheck.words(text))
    refused, why, more = False, "", 0
    if dups:
        d = dups[0]
        other = d["b"] if d["a"] == key else d["a"]
        same_place = bool(place) and re.search(r"\b%s\b" % re.escape(place.lower()), pages[other].lower())
        refused = True
        # How many more words of its own the page needs before it stops reading as the other one: the shared
        # five-word runs must fall under the threshold's share of everything either page says.
        a = pagecheck.shingles(pagecheck.masked(text, places))
        b = pagecheck.shingles(pagecheck.masked(pages[other], places))
        shared = len(a & b)
        more = max(0, int(math.ceil(shared / threshold - shared - len(b - a))) - len(a - b))
        if same_place:
            why = ("%s already covers this for %s (%.0f%% the same once place names are masked); update that page "
                   "instead of adding a second one" % (other, place, 100 * d["similarity"]))
        else:
            why = ("it reads as %s with the place swapped (%.0f%% the same once place names are masked), which Google "
                   "calls a doorway page. Either add a %s section to that page, or give this one about %d more words "
                   "of real %s facts the other page does not have" % (other, 100 * d["similarity"], place, more, place))
    verdict = "doorway" if refused else ("thin" if words < pagecheck.THIN_WORDS else
                                         ("needs local facts" if slots else "ready for a person"))
    return {"refused": refused, "why": why, "verdict": verdict, "near_duplicates": dups, "compared": len(pages) - 1,
            "words": words, "slots": slots, "local_facts": facts, "more_words": more}


STORY_STREET = re.compile(r"\b\d{1,6}\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s+(?:St|Street|Rd|Road|Ave|Avenue|Dr|Drive|Ln|"
                          r"Lane|Ct|Court|Way|Pl|Place|Blvd|Pike|Hwy|Highway|Cir|Circle|Trl|Trail)\b|"
                          r"\b(?:on|off)\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\s+(?:St|Street|Rd|Road|Ave|Avenue|Dr|Drive|"
                          r"Ln|Lane|Ct|Court|Way|Pike|Trail)\b")


def story_problems(story: str) -> list[str]:
    """Why an owner's closing story may not go on a public page as written (empty when it may): the landing page
    copy rules, and a street or house number (first name and town at most, as every story here)."""
    out = ["%s" % b for b in blocks(story, "landing_page")]
    if STORY_STREET.search(story or ""):
        out.append("it names a street or a house number")
    return out


def page_draft(topic: str, profile: dict, existing_pages: dict | None = None, *, local_notes: list[str] | None = None,
               prose: dict | None = None, threshold: float = pagecheck.DOORWAY, story: str = "") -> dict:
    """A local page (a situation such as an inherited house, or an area such as a city) with slots for real local
    facts, an honest comparison, an FAQ, structured data (Service, FAQPage, BreadcrumbList), checked with the
    landing page copy rules and with pagecheck against the pages that exist. Refused as a doorway when it reads as
    another page with the place swapped. local_notes are real facts a person gave; prose replaces the intro.
    Every H2 is a seller's question with a two-sentence answer under it, a comparison topic carries one table, and
    `story` is the owner's own closing story (the brief's, owner-sourced); without one the page shows STORY_SLOT."""
    pl = places_of(profile)
    raw, place = split_place(topic, profile)
    kind, t, page_id, place = _page_kind(topic, profile)
    v = _vars(profile, place, pl)
    notes = [_clean(n) for n in (local_notes or []) if _clean(n)]
    kept_notes, note_problems = [], []
    for n in notes:
        bad = blocks(n, "landing_page")
        if bad:
            note_problems.append("a local fact was left out: %s" % "; ".join(str(b) for b in bad))
        else:
            kept_notes.append(n)
    prose = dict(prose or {})
    prose_notes = []
    if prose.get("intro"):
        if blocks(prose["intro"], "landing_page") or ungrounded_numbers(prose["intro"], " ".join(kept_notes)):
            prose_notes.append("the drafted intro broke a rule or stated a number nobody gave, so the template's "
                               "intro stands")
            prose.pop("intro")
        else:
            prose["intro"] = _clean(prose["intro"])
    story = _clean(story)
    if story and story_problems(story):
        prose_notes.append("the owner's story was left out (%s), so the placeholder stands; a person adds it by hand "
                           "after the privacy check" % "; ".join(story_problems(story))[:200])
        story = ""
    page = _page_parts(kind, t, raw, v, pl, kept_notes, prose, story)
    text = page_text(page)
    site = v["site"].rstrip("/")
    slug = ytmeta.slug(page["h1"])
    url = ("%s/%s/" % (site, slug)) if site else "/%s/" % slug
    schema_nodes = [schema_ld.service(profile, page["name"], page["intro"], url, places=[place]),
                    schema_ld.faq(page["faq"])]
    if site:
        schema_nodes.append(schema_ld.breadcrumbs([("Home", site + "/"), (page["h1"], url)]))
    copy = page_findings(text, facts=facts_of(profile),
                         extra={"headline": page["h1"], "subhead": page["subhead"], "cta": page["cta"], "market": place})
    review = review_page(text, place, profile, existing_pages, threshold=threshold)
    blocked = compliance.blocking(copy)
    refused = review["refused"] or bool(blocked)
    why = review["why"] or ("; ".join(str(b) for b in blocked) if blocked else "")
    needs = []
    if review["slots"]:
        needs.append("fill the %d local fact slots from their sources before it goes live" % review["slots"])
    if not page["story"]:
        needs.append("a real closing story from the owner in place of the story placeholder (no seller's name, "
                     "street or price unless the seller gave written permission)")
    if not site:
        needs.append("business.site in the inbound profile, for the page address and the breadcrumbs")
    needs.append("the page's form needs consent language beside the phone field (reviewed by counsel)")
    # Where each statement that is not the template's general guidance comes from: a filled slot names its source,
    # a person's fact and the owner's story are theirs.
    sources = [{"claim": f, "source": s} for f, s in page["local"]] + \
        [{"claim": n, "source": "given in the ask"} for n in kept_notes] + \
        ([{"claim": page["story"], "source": "the owner (the business brief)"}] if page["story"] else [])
    return {"ok": not refused, "refused": why if refused else "", "kind": kind, "topic": topic, "topic_id": page_id,
            "place": place, "url": url, "page": page, "text": text, "markdown": page_markdown(page),
            "html": page_html(page, schema_nodes), "schema": schema_nodes,
            "checks": [str(f) for f in copy], "review": review, "needs": needs, "sources": sources,
            "notes": note_problems + prose_notes}
