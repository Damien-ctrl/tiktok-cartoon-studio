"""Local narration and motion cues for Clara's first episode only."""

BEATS = [
    ("Something rattled inside Mom's old recipe book the night I finally opened it again.",
     "Clara alone beside the bakery counter at midnight, holding the closed leather book.",
     "Clara tilts the book twice, freezes and turns her head toward the sound."),
    ("The last customers had gone home, and the dough still needed another hour to rise.",
     "A covered mixing bowl beside the book under warm pendant lights, empty bakery beyond.",
     "She lifts the cloth, checks the dough and gently tucks the cloth back in."),
    ("I wanted to make her cinnamon rolls exactly the way she made them on Sundays.",
     "Clara at the floury wooden counter with a jar of cinnamon and the book.",
     "She opens the jar, breathes in slowly and closes her eyes with a small smile."),
    ("Ever since we lost her, mine had come out just a little too dry.",
     "Clara beside a cooling rack of cinnamon rolls, soft amber oven light.",
     "She breaks a roll apart and watches dry crumbs tumble through her fingers."),
    ("I turned to the page with a buttery thumbprint right beside the baking time.",
     "The open book on the counter, a translucent butter stain on the yellowed paper.",
     "Clara turns a delicate page and follows the curve of the stain with her thumb."),
    ("For a second, I could almost feel her hand guiding mine across the page.",
     "Clara leaning over the open book, her fingertips resting on the old butter stain.",
     "She blinks slowly as tears gather, then presses her palm flat against the page."),
    ("Then I heard that little rattle again, somewhere underneath the heavy brown leather cover.",
     "The book resting across Clara's palms with its worn brown spine facing the camera.",
     "Clara tips the book sideways and raises it to her ear, eyebrows lifting."),
    ("I shook it gently, and a little cloud of flour drifted onto my apron.",
     "Clara holding the book above her butter-yellow apron in the pool of golden light.",
     "She gives the book a gentle shake and looks down as flour settles on her apron."),
    ("That was when I noticed a loose corner in the lining of the cover.",
     "A tiny curled edge of fabric inside the back cover beside Clara's floury fingers.",
     "She brushes flour away and carefully slips her fingernail beneath the curled fabric."),
    ("I eased the fabric back and found a little pocket sewn into the leather.",
     "Clara bent over the counter, a narrow seam hidden beneath the brown fabric lining.",
     "She slowly peels the lining back, revealing the opening of a shallow stitched pocket."),
    ("Inside was a sealed envelope with my name on it in my mother's handwriting.",
     "Clara holding a cream envelope from the hidden pocket, writing facing her and away from view.",
     "She draws out the sealed envelope, recognizes it and stops with her thumb under the flap."),
]


def prepared_scenes(episode):
    if not (episode.get("title")=="The Hidden Page" and episode["part_number"]==1
            and episode["total_parts"]==4 and episode["character_sheet"].startswith("Clara,")
            and episode["scenes"][0]["narration"]=="Mom's book hid secrets."):
        return None
    return [dict(narration=line,visual=visual,motion=action+" Gentle camera push-in.")
            for line,visual,action in BEATS]
