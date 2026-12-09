"""What a typed door-knock message means (agents/doorknock/words.py). No network, no model, invented streets."""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from agents.doorknock import settings, words as w  # noqa: E402

STOPS = [
    {"n": 1, "street": "100 Example St", "city": "Knoxville"},
    {"n": 2, "street": "2380 Samplevania Ave", "city": "Knoxville"},
    {"n": 3, "street": "45 N Testwood Rd", "city": "Maryville"},
    {"n": 4, "street": "7 Example Ct", "city": "Knoxville"},
    {"n": 5, "street": "100 Demo Ln", "city": "Knoxville"},
    {"n": 6, "street": "900 Sample Old Pike", "city": "Powell"},
    {"n": 7, "street": "3 Example Way", "city": "Knoxville"},
]
THU = date(2026, 12, 3)


def ns(text):
    h = w.take_house(text, STOPS)
    return [s["n"] for s in h.stops], h.rest


# ------------------------------------------------------------------ which house
@pytest.mark.parametrize("text,want,rest", [
    ("4 no answer", [4], "no answer"),
    ("4. no answer left packet", [4], "no answer left packet"),
    ("#4 not home", [4], "not home"),
    ("stop 4 - not home", [4], "not home"),
    ("house 4: vacant", [4], "vacant"),
    ("4", [4], ""),
    ("2380 samp talked to wife, call Thursday", [2], "talked to wife, call Thursday"),
    ("2380 Samplevania Ave Knoxville no answer", [2], "no answer"),
    ("2380 no answer", [2], "no answer"),
    ("45 testwood no answer", [3], "no answer"),
    ("45 N Testwood Road, Maryville: not home", [3], "not home"),
    ("900 sample old pike left packet", [6], "left packet"),
    ("100 example no answer", [1], "no answer"),
    ("100 demo lane no answer", [5], "no answer"),
])
def test_one_house(text, want, rest):
    assert ns(text) == (want, rest)


def test_a_full_address_with_its_state_and_zip():
    s = [{"n": 1, "street": "100 Example St", "city": "Knoxville", "st": "TN", "zip": "37917"}]
    h = w.take_house("100 Example Street, Knoxville, TN 37917 no answer", s)
    assert [x["n"] for x in h.stops] == [1] and h.rest == "no answer" and h.sure
    assert sorted(x["n"] for x in w.take_house("3 n/a", STOPS).stops) == [3, 7]


def test_two_houses_with_one_number_are_a_question():
    h = w.take_house("100 no answer", STOPS)
    assert sorted(s["n"] for s in h.stops) == [1, 5] and h.named


def test_a_list_number_that_is_also_a_house_number_is_a_question():
    h = w.take_house("3 no answer", STOPS)
    assert sorted(s["n"] for s in h.stops) == [3, 7]
    assert [s["n"] for s in w.take_house("stop 3 no answer", STOPS).stops] == [3]
    assert [s["n"] for s in w.take_house("3 example no answer", STOPS).stops] == [7]


def test_a_street_that_is_not_on_the_list_is_never_a_list_number():
    h = w.take_house("5 Maple Ave no answer", STOPS)
    assert h.stops == [] and h.named
    h = w.take_house("4521 Maple no answer", STOPS)
    assert h.stops == [] and h.named


TWO = [{"n": 1, "street": "2400 N Example St"}, {"n": 2, "street": "214 Old Sample Pike"}, {"n": 3, "street": "%d White Oak Ln" % 1204},
       {"n": 4, "street": "%d Church St" % 88}, {"n": 5, "street": "%d Martin Mill Pike" % 410}]


@pytest.mark.parametrize("text,want,sure", [
    ("2400 N Example no answer", [1], True), ("2400 example no answer", [1], True), ("2400 north example street: no answer", [1], True),
    ("2400 S Example no answer", [1], False), ("2400 Example Ave no answer", [1], False),     # the other side of town: asked about
    ("214 old sample no answer", [2], True), ("214 Old Demo Rd no answer", [], True),        # another street altogether
])
def test_the_direction_and_the_ending_must_agree(text, want, sure):
    h = w.take_house(text, TWO)
    assert [s["n"] for s in h.stops] == want and (h.sure is sure or not want) and h.named


@pytest.mark.parametrize("text", ["nobody home, white truck in the drive", "no answer, they were at church", "talked to Martin, call Thursday",
                                  "left packet, no answer, black dog and a white fence"])
def test_a_street_word_in_a_sentence_is_not_a_house(text):
    assert w.take_house(text, TWO).stops == []


def test_a_street_named_alone_is_always_asked_about():
    for text, n in (("white oak no answer", 3), ("church st no answer", 4), ("martin mill, nobody home", 5)):
        h = w.take_house(text, TWO)
        assert [s["n"] for s in h.stops] == [n] and h.sure is False


@pytest.mark.parametrize("text,want,sure", [
    ("2 cars at 100 example, nobody came out", [1], True), ("2:15 no answer at 100 example", [1], True), ("2pm 4 no answer", [4], True),
    ("at 2:15 pm no answer", [], True), ("2 kids answered the door, mom is at work", [2], False), ("2 doors down they are out too", [], True),
    ("3 truck in driveway no answer", [3], False), ("2 vacant lots next door", [2], False), ("2 tenants in a row", [2], False),
    ("4 not home so far", [4], False), ("1 packet left", [], True), ("2 packets", [], True), ("1 packet down", [], True),
    ("3 no answer at 100 demo ln", [3, 5, 7], False), ("5 big dog in the yard nobody home", [5], False),
])
def test_a_number_that_counts_something_is_not_a_house(text, want, sure):
    h = w.take_house(text, STOPS)
    assert sorted(s["n"] for s in h.stops) == want and (h.sure is sure or not want)


@pytest.mark.parametrize("text", ["10 min away", "2 more then lunch", "3 left", "4 to go", "12 miles out", "no 1 answered", "5 days till the sale"])
def test_chatter_with_a_number_names_no_house(text):
    h = w.take_house(text, STOPS)
    assert h.stops == [] and h.named is False


def test_left_something_is_never_a_count():
    for text in ("4 left a business card, no answer", "4 left it on the porch, no answer", "4 left a note with the wife", "4 left one of our cards"):
        assert [s["n"] for s in w.take_house(text, STOPS).stops] == [4], text


def test_three_left_a_packet_is_still_house_three():
    assert 3 in [s["n"] for s in w.take_house("3 left packet", STOPS).stops]
    assert [s["n"] for s in w.take_house("stop 3 left a card", STOPS).stops] == [3]


@pytest.mark.parametrize("text", ["1 and 4 no answer", "1, 4 no answer", "1 & 4 left packets", "1 no answer 4 left packet",
                                  "no answer at 100 example and 2380 samplevania", "1: no answer; 2: left packet", "1) no answer 2) left packet",
                                  "1 - no answer, 2 - left packet", "100 example no answer, 2380 left packet", "1 no answer\n4: vacant",
                                  "1 no answer, 2 same", "1 no answer/2 left packet", "1 no answer 2 = left packet", "1 no ans 2 lp", "1 vacant and 2 as well",
                                  "1 no answer, at 2 left packet", "100 example, 2380 samplevania ave no answer",
                                  "no answer at 100 example st, 2380 samplevania ave", "100 example and 7 example ct vacant",
                                  "left packets: 100 example, 45 testwood rd", "no answer at 100 example, left packet at 2380",
                                  "1 no answer, 12 oak ln vacant", "100 example no answer. 12 old oak road is vacant", "no answer at 100 example, 12 oak ln no answer"])
def test_two_houses_in_one_line_are_never_one(text):
    h = w.take_house(text, STOPS)
    assert h.several and h.stops == []


@pytest.mark.parametrize("text", ["100 example apt 2 no answer", "100 example, unit 45, no answer", "1 no answer, lot 2380", "1 no answer, gate code 2380",
                                  "1 someone else answered, owner moved to 12 oak ln", "100 example 2 dogs in the drive no answer",
                                  "1 no answer 2 trucks in the drive, left packet", "100 example no answer, sale is 12/18/2380", "1 no answer, $2380 tax bill on the door",
                                  "1 no answer, call 865-001-2380", "100 example no answer, 100 percent sure", "1 talked to owner, works at 12 oak ln",
                                  "12 oak ln no answer"])
def test_a_number_or_an_address_in_the_words_is_not_a_second_house(text):
    assert w.take_house(text, STOPS).several is False


def test_one_number_and_name_with_two_endings():
    two = [{"n": 1, "street": "100 Example St", "record": "a"}, {"n": 2, "street": "100 Example Ave", "record": "b"}]
    for text in ("100 example st and 100 example ave both no answer", "no answer at 100 example st, 100 example ave"):
        assert w.take_house(text, two).several, text
    for text, want in (("100 example st no answer", ["a"]), ("no answer at 100 example ave", ["b"]), ("100 example no answer", ["a", "b"])):
        h = w.take_house(text, two)
        assert [s["record"] for s in h.stops] == want and not h.several, text


REVIEW = [{"n": i, "street": street, "city": "Knoxville", "st": "TN", "zip": "37917", "record": "r%d" % i} for i, street in enumerate(
    ["100 Example St", "2380 Samplevania Ave", "45 N Testwood Rd", "214 Old Sample Pike", "100 Demo Ln"], 1)]


@pytest.mark.parametrize("text", [
    "1 left packet in the box 4 no answer", "1 left card on the floor 4 no answer", "1 nh, 4 nh", "1 no answer, same at 4", "1 no answer, 4 didn't answer",
    "no answer at 100 example, left packet at 4", "left packet at 100 example and 4", "house 1 no answer, 2380 samplevania left packet", "1 no answer, 40 left packet",
    "1, 2, 4 no answer", "100 example no answer 4 the same", "1 no answer, 4 the same", "1 left packet 4 wife answered", "100 example no answer 214 old sample same", "1 2 4 no answer", "1 4 no answer", "1 no answer 2 no answer 4 vacant", "1 - no answer / 4 - vacant",
    "100 example and 2380 no answer", "100 example, 214 old sample", "#1 no answer #2 vacant", "stop 1 no answer stop 2 vacant", "1 no answer; 2", "1 no answer & 4",
    "1 not 2 no answer", "40 no answer, 1 left packet", "12 oak ln no answer, 1 left packet"])
def test_two_places_in_one_line_are_two_houses(text):
    h = w.take_house(text, REVIEW)
    assert h.several and h.stops == []


@pytest.mark.parametrize("text, want, sure", [
    ("100 example gate code is 2380", [1], True), ("1. 100 Example St no answer", [1], True), ("1. 100 Example St\nno answer", [1], True),
    ("1 talked to owner at 4", [1], True), ("1 talked to owner, come back at 4", [1], True), ("1 talked to owner, call between 3 and 4", [1], True),
    ("1 talked to owner, come back after 3 or 4", [1], True), ("1 no answer, attempt 2", [1], True), ("1 no answer 2nd time", [1], True), ("1 no answer, 2 cars", [1], True),
    ("1 talked to owner, has 2 kids and 4 dogs", [1], True), ("1 wife said call 865-000-5502 or 4 pm", [1], True), ("1 no answer. 4 not home so far", [1], False),
    ("1 next to 2380 samplevania, no answer", [1, 2], False), ("1 left packet on door 2 cars in drive", [1], True), ("1 knocked on door 3 times no answer", [1], True),
    ("1 vacant house 2 broken windows", [1], True), ("100 example, talked to owner at 4", [1], True), ("100 example, no answer at 4", [1], True), ("100 example. nobody home at 2", [1], True), ("1 talked to wife, owner home at 5", [1], True),
    ("1 talked to owner, come back 4 or 5", [1], True), ("2 attempts at 100 example st, no answer", [1], True), ("1 talked to owner, 2 tenants upstairs", [1], True),
    ("2 big dogs at 100 example, nobody home", [2, 1], False), ("1 owner lives at 12 oak ln, no answer", [1], True), ("1 no answer, mail goes to 12 oak ln, left packet", [1], True),
    ("house 1 no answer, across from 2380 samplevania", [1], True), ("no answer next to 100 example", [1], False), ("100 example unit 2 no answer", [1], True),
    ("1 talked to wife, kids are 4 and 2", [1], True), ("1 talked to owner, its a 3 and 2", [1], True),
    ("3 no answer at 100 demo ln", [3, 5], False), ("2 no answer at 100 example", [2, 1], False), ("1 next to 2380 samplevania", [1, 2], False),
    ("4 no answer, gate code 2380", [4], True), ("100 example gate code 2380 no answer", [1], True), ("100 example lockbox 2380, no answer", [1], True), ("100 example owner wants 100k", [1], True), ("1 interested, wants 45 thousand", [1], True), ("1 no answer (2 of 3)", [1], True),
    ("100 example (house 1) no answer", [1], True), ("house 1, 100 example, no answer", [1], True), ("1 no answer, 2 doors down is vacant", [1], True),
    ("214 old sample no answer", [4], True), ("214 old 33 hwy no answer", [], True), ("214 sample no answer", [], True)])
def test_one_place_in_a_line_is_one_house(text, want, sure):
    h = w.take_house(text, REVIEW)
    assert ([s["n"] for s in h.stops], h.sure, h.several) == (want, sure, False)


def test_a_command_is_about_the_house_it_opens_with():
    h = w.take_house("1 mail goes to 2380 samplevania", REVIEW, opening=True)
    assert [s["n"] for s in h.stops] == [1] and h.rest == "mail goes to 2380 samplevania"
    h = w.take_house("100 example lockbox 2380", REVIEW, opening=True)
    assert [s["n"] for s in h.stops] == [1] and h.rest == "lockbox 2380"
    assert w.take_house("1 and 4 have dogs", REVIEW, opening=True).several
    for text in ("1 2", "1 2 4", "house 1 house 2", "1, 2"):
        assert w.take_house(text, REVIEW, opening=True).several, text
    assert not w.take_house("1 2 dogs", REVIEW, opening=True).several
    assert w.take_house("4 oak ln dog", REVIEW, opening=True).stops == []            # an address that is not on the list, not house 4


def test_one_record_at_two_doors_is_two_houses():
    house = {"n": 1, "street": "100 Example St", "city": "Knoxville", "record": "a"}
    door = {"n": 4, "street": "45 Example Ct", "city": "Maryville", "record": "a", "about": "100 Example St, Knoxville"}
    assert w.uniq([house, door]) == [house, door] and w.uniq([house, dict(house, n=9)]) == [house]
    assert w.take_house("100 example no answer, 45 example no answer", [house, door]).several
    assert [s["n"] for s in w.take_house("100 example vacant", [house, door]).stops] == [1]


def test_a_town_that_was_typed_is_read():
    two = [{"n": 1, "street": "100 Example St", "city": "Maryville", "st": "TN", "zip": "37801", "record": "a", "about": "100 Example St, Knoxville"}]
    assert not w.take_house("100 Example St, Knoxville no answer", two).sure
    assert w.take_house("100 Example St, Maryville no answer", two).sure and w.take_house("100 example no answer", two).sure
    assert not w.take_house("100 example st 37917 no answer", two).sure and w.take_house("100 example st 37801 no answer", two).sure
    both = [{"n": 1, "street": "7 Example Ct", "city": "Maryville", "record": "a"}, {"n": 2, "street": "7 Example Ct", "city": "Knoxville", "record": "b"}]
    assert [s["record"] for s in w.take_house("7 example ct knoxville no answer", both).stops] == ["b"]
    assert [s["record"] for s in w.take_house("7 example no answer", both).stops] == ["a", "b"]


def test_one_door_that_is_two_stops_is_asked_about():
    two = [{"n": 1, "street": "45 Example Ct", "city": "Maryville", "record": "a", "about": "100 Example St"},
           {"n": 2, "street": "45 Example Ct", "city": "Maryville", "record": "b", "about": "102 Example St"}]
    for text in ("45 example no answer", "no answer at 45 example ct", "45 Example Ct, Maryville: left packet"):
        h = w.take_house(text, two)
        assert [s["record"] for s in h.stops] == ["a", "b"] and not h.several, text
    assert [s["record"] for s in w.take_house("2 no answer", two).stops] == ["b"]


def test_a_line_for_each_house_is_a_message_for_each():
    assert w.entries("1 no answer\n2 no answer left packet", STOPS) == ["1 no answer", "2 no answer left packet"]
    assert w.entries("todays doors\n1 no answer\n2 vacant", STOPS) == ["1 no answer", "2 vacant"]
    assert w.entries("100 example no answer\ndog in the yard", STOPS) == ["100 example no answer\ndog in the yard"]
    assert w.entries("1 talked to owner\n2 dogs in the yard", STOPS) == ["1 talked to owner\n2 dogs in the yard"]
    assert w.entries("1\nno answer\n2\nleft packet", STOPS) == ["1\nno answer", "2\nleft packet"]
    for text in ("1 no answer, attempt 2, left packet", "1 talked to owner, come back at 4, left packet"):
        assert w.take_house(text, STOPS).several is False, text
    assert w.entries("one line", STOPS) == ["one line"]


def test_only_a_house_answers_which_house():
    for text, n in (("4", 4), ("stop 4", 4), ("house 4", 4), ("100 example", 1), ("the one at 2380 samplevania", 2), ("stop 3", 3)):
        assert (w.only_house(text, STOPS) or {}).get("n") == n, text
    for text in ("4 vacant", "4 talked to owner", "100 example interested", "100 example told us to stop", "3", "no", "the blue one"):
        assert w.only_house(text, STOPS) is None, text


def test_an_unknown_word_after_a_list_number_is_not_sure():
    h = w.take_house("5 big dog in the yard nobody home", STOPS)
    assert [s["n"] for s in h.stops] == [5] and h.sure is False
    assert w.take_house("5 nobody home", STOPS).sure is True


def test_an_address_inside_the_words():
    assert ns("talked to the wife at 2380 Samplevania")[0] == [2]
    assert ns("samplevania was not home")[0] == [2]
    assert ns("anyone want lunch")[0] == []
    assert w.take_house("anyone want lunch", STOPS).named is False


def test_a_number_past_the_list_matches_nothing():
    h = w.take_house("40 no answer", STOPS)
    assert h.stops == [] and h.named


# ------------------------------------------------------------------ which result
@pytest.mark.parametrize("text,code", [
    ("no answer", "none"), ("not home", "none"), ("nobody home", "none"), ("no one answered", "none"),
    ("no ans", "none"), ("n/a", "none"), ("na left pkt", "packet"), ("no ans, left pkt", "packet"),
    ("never answered", "none"), ("door not answered", "none"), ("they have not answered", "none"), ("nobody ever answered", "none"),
    ("no 1 answered", "none"), ("no answer, no car in the drive", "none"), ("no answer, looks vacant", "vacant"),
    ("wrong house number on the mailbox, no answer", "none"),
    ("no answer left packet", "packet"), ("not home, left the packet on the door", "packet"), ("left packet", "packet"),
    ("nobody home dog in the yard", "none"),
    ("talked to wife, call Thursday", "talked"), ("spoke to the owner for ten minutes", "talked"),
    ("renter answered, owner lives out of town", "someone"), ("talked to his son", "someone"),
    ("looks vacant", "vacant"), ("house is empty and boarded up", "vacant"),
    ("wrong house", "wrong"), ("couldn't find it", "wrong"),
    ("interested", "interested"), ("Not interested.", "not_interested"), ("refused", "not_interested"),
    ("told us to stop", "stop"), ("owner died", "died"),
])
def test_results_a_rule_may_act_on(text, code):
    assert w.result(text) == (code, True)


@pytest.mark.parametrize("text", [
    "his wife passed away last year, he wants to sell",      # a death that is not the owner's
    "she said she might be interested after the holidays",
    "told us to stop by again saturday",                     # an invitation, not a refusal
    "neighbor says they moved out",
    "he said don't come back without an offer",
    "yelled through the door", "", "big dog",
    "no answer, not vacant, truck in the drive", "doesn't look vacant, no answer", "handed the wife the packet",
    "gave the owner the packet, she will read it", "gave him a packet and he shut the door", "left packet with the wife",
    "haven't spoke to anyone", "no answer but I talked to the neighbor",
    "neighbor says he moved out last year", "owner not home, wife said no thanks", "no answer, house is not empty",
    "refused to open the door", "has not moved out", "not a vacant house, no answer", "not home, not vacant",
])
def test_results_a_rule_never_decides(text):
    assert w.result(text)[1] is False


def test_told_us_to_stop_needs_a_yes_and_so_does_a_death():
    assert settings.RESULTS["stop"].sure and settings.RESULTS["died"].sure
    assert not settings.RESULTS["packet"].form and settings.RESULTS["talked"].form


# ------------------------------------------------------------------ commands
@pytest.mark.parametrize("text,name,number,rest", [
    ("list", "list", 0, ""), ("list 8", "list", 8, ""), ("route 10 from 9 Example Rd, Knoxville", "list", 10, "9 Example Rd, Knoxville"),
    ("list from 9 Example Rd", "list", 0, "9 Example Rd"), ("more", "more", 0, ""),
    ("undo", "undo", 0, ""), ("undo 3", "undo", 0, "3"), ("undo the last one", "undo", 0, ""),
    ("skip 4", "skip", 0, "4"), ("add 12 Example St", "add", 0, "12 Example St"),
    ("start 9 Example Rd Knoxville", "start", 0, "9 Example Rd Knoxville"), ("start at 9 Example Rd", "start", 0, "9 Example Rd"),
    ("status 3 warm lead", "status", 0, "3 warm lead"), ("note 3 owner works nights", "note", 0, "3 owner works nights"),
    ("add a note to 3 owner works nights", "note", 0, "3 owner works nights"),
    ("show 3", "show", 0, "3"), ("name Sam", "name", 0, "Sam"), ("my name is sam", "name", 0, "Sam"), ("help", "help", 0, ""),
    ("skip stop 4 gate locked", "skip", 0, "stop 4 gate locked"), ("show me 3", "show", 0, "3"),
])
def test_commands(text, name, number, rest):
    c = w.command(text)
    assert c is not None and (c.name, c.number, c.text) == (name, number, rest)


@pytest.mark.parametrize("text", ["3 no answer", "2380 samp not home", "good morning", "it's vacant", "this is vacant",
                                  "I'm here", "i'm done", "edit 3: no answer", "confirm 3", "what about house 3",
                                  "list\n3 no answer",
                                  # everyday talk that opens with a command's word
                                  "I'm Sam", "I'm freezing", "I'm hungry", "call me later", "start without me", "start with the west side",
                                  "add me to that thread", "skip lunch?", "show off", "note to self buy packets",
                                  "status of the route?", "name tags", "list the reasons"])
def test_not_commands(text):
    assert w.command(text, STOPS) is None


def test_a_note_keeps_its_lines():
    c = w.command("note 3 first line\nsecond line")
    assert c.name == "note" and c.text == "3 first line\nsecond line"


def test_a_name_is_read_only_as_an_answer():
    assert [w.a_name(x) for x in ("Sam", "I'm sam", "it's Dana.", "ok", "no", "what name do you mean")] == ["Sam", "Sam", "Dana", "", "", ""]
    assert [w.a_name(x) for x in ("vacant", "Vacant", "oops", "replace", "list", "undo", "both")] == [""] * 7


@pytest.mark.parametrize("text", ["undo", "undo last one", "undo that one", "undo please", "undo my last", "undo last knock", "undo it please", "oops undo",
                                  "undo the last", "undo last", "Oops, undo that!", "take that back", "scratch that"])
def test_an_undo_is_heard_however_it_is_said(text):
    c = w.command(text, STOPS)
    assert c is not None and c.name == "undo" and c.text == ""


def test_an_undo_with_anything_else_is_still_an_undo():
    assert w.command("undo 4", STOPS).text == "4" and w.command("undo your seatbelt", STOPS).text == "your seatbelt"


def test_only_plain_words_count_outside_the_thread():
    assert [w.plainly(x) for x in ("replace", "Count it", "count both", "both", "again", "fix it", "new one")] == [True, True, True] + [False] * 4


def test_stop_is_never_read_as_a_no():
    assert w.answer("stop") == ""


def test_answers():
    assert [w.answer(x) for x in ("yes", "Yep.", "no", "cancel", "replace", "count it", "again", "3 no answer")] == \
        ["yes", "yes", "no", "no", "replace", "count", "count", ""]


# ------------------------------------------------------------------ status by name, and when to go back
def test_lead_status_by_name():
    assert w.lead_status("warm lead") == "Warm Lead"
    assert w.lead_status("to hot") == "Hot Lead"
    assert w.lead_status("follow up") == "follow_up"
    assert w.lead_status("sold") == ""


@pytest.mark.parametrize("text,want", [
    ("call Thursday", date(2026, 12, 10)), ("come back saturday", date(2026, 12, 5)), ("try again tomorrow", date(2026, 12, 4)),
    ("go back 12/9", date(2026, 12, 9)), ("wants us back next week", date(2026, 12, 10)),
    ("sale is thursday", None), ("come back 2/30", None), ("come back 12/1/2025", None), ("talked to owner", None),
])
def test_come_back(text, want):
    assert w.come_back(text, THU) == want


# ------------------------------------------------------------------ Slack's markup
def test_plain_undoes_slack_and_never_tags_a_person():
    assert w.plain("<@U123> 3 no answer &amp; left packet") == "3 no answer & left packet"
    assert w.plain("his cell is <tel:8655550101|865-555-0101>") == "his cell is 865-555-0101"
    assert w.plain("see <https://example.test/x|the page>") == "see the page"
    assert w.plain("&lt;user&gt;c0ffee00&lt;/user&gt; hi") == "c0ffee00 hi"
    assert w.plain("a" + chr(0x2014) + "b") == "a, b"
    assert w.plain("first\n\n  second ") == "first\nsecond"
    assert w.scrub("call 865-555-0101 now") == "call now"


@pytest.mark.parametrize("text", ["865 - 555 - 0123", "555-0123", "865" + chr(0x2013) + "555" + chr(0x2013) + "0123", "865/555/0123",
                                  "(865) - 555-0123", "865 555 01 23", "1-(865)-555-0123", "865.555.0123", "8655550123", "555.0123",
                                  "+1 865 555 0123", "someone@example.test"])
def test_no_phone_number_or_email_survives(text):
    assert w.scrub("call " + text + " after five") == "call after five"


@pytest.mark.parametrize("text", ["sale 2026-12-10 at noon", "2380 Samplevania Ave", "paid $250000 in 2019", "Knoxville TN 37917", "attempt 2 of 3",
                                  "seen 2026-12-03 14:05", "12/10/2026", "100 of 2400", "Auction moved to 12/15/2026 11:00 AM",
                                  "sale 12/10/2026 (10 days)", "100 - 2400 sqft", "2026-11-13 2400 Example", "lot 123-4567", "from 100-2400 block",
                                  "unpaid 2022 2023 24", "gate code 1234 5678 90", "parcel 123-4567-89"])
def test_dates_and_addresses_are_not_phone_numbers(text):
    assert w.scrub(text) == text


def test_the_owners_last_name_is_taken_out_and_nobody_elses():
    owner = [("Maria", "Alpha"), ("Jo", "White")]
    assert w.scrub("Living owner Maria Alpha, not an heir case", owner) == "Living owner Maria, not an heir case"
    assert w.scrub("Maria L. Alpha signs", owner) == "Maria signs"
    assert w.scrub("ALPHA, MARIA owns it", owner) == "MARIA owns it"
    assert w.scrub("Spoke to Mrs Alpha's sister Dana Beta", owner) == "Spoke to the owner's sister Dana Beta"
    assert w.scrub("Alpha was home, white truck, a White van", owner) == "the owner was home, white truck, a White van"
    assert w.scrub("Jo White signs", owner) == "Jo signs"
    assert w.scrub("Both owners, Maria and Amy Rebecca Alpha, are alive", owner) == "Both owners, Maria and Amy Rebecca, are alive"
    assert w.scrub("talked to alpha's sister", owner) == "talked to the owner's sister"
    for stored, said in (("Mcdonald", "McDonald"), ("OBRIEN", "O'Brien"), ("Alpha Jr", "Alpha"), ("Beta & Gamma", "Gamma"), ("Lee", "Lee"), ("Miller", "Miller")):
        assert w.scrub("Called %s, no answer" % said, [("Sam", stored)]) == "Called, no answer", stored
        assert said not in w.scrub("%s was home" % said, [("Sam", stored)]), stored
    assert w.scrub("sleep in the lee of the hill", [("Sam", "Lee")]) == "sleep in the lee of the hill"
    assert w.scrub("the Millers are moving", [("Sam", "Miller")]) == "the owners are moving"
    assert w.scrub("de la cruz was home", [("Sam", "De La Cruz")]) == "the owner was home"
    assert w.scrub("Smith said call", [("Sam", "Smith-Jones")]) == "the owner said call"
    assert w.scrub("M. Alpha signs", owner) == "M. signs"


# ------------------------------------------------------------------ when a house comes back
def test_next_day():
    s = settings.settings(None)
    sale = date(2026, 12, 31)
    assert settings.next_day("none", THU, sale, None, s) == date(2026, 12, 5)
    assert settings.next_day("packet", date(2026, 12, 26), sale, None, s) == date(2026, 12, 27)
    assert settings.next_day("none", date(2026, 12, 30), sale, None, s) is None         # never on or after the sale
    assert settings.next_day("vacant", THU, sale, None, s) is None
    assert settings.next_day("vacant", THU, sale, date(2026, 12, 9), s) == date(2026, 12, 9)
    assert settings.next_day("interested", THU, sale, None, s) is None
    assert settings.next_day("none", date(2026, 12, 29), date(2026, 12, 31), None, s) == date(2026, 12, 30)


def test_settings_block_is_checked():
    class St(dict):
        pass
    assert settings.block_problems(St()) == []
    assert settings.block_problems(St(days="ten"))
    assert settings.block_problems(St(max_stops=30))
    assert settings.block_problems(St(lists="Foreclosure"))
    assert settings.block_problems(St(unknown_equity="yes"))
    assert settings.block_problems(St(sale_fields=[]))
