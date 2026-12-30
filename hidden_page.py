"""Local narration and motion cues for Clara's first episode only."""

BEATS = [
    ("The first time I opened Mom's recipe book after her funeral, something rattled inside the cover.",
     "Clara alone beside the bakery counter at midnight, holding the closed leather book.",
     "Clara tilts the book twice, freezes and turns her head toward the sound."),
    ("I'd just locked the bakery for the night, and my dough still needed another hour to rise.",
     "A covered mixing bowl beside the book under warm pendant lights, empty bakery beyond.",
     "She lifts the cloth, checks the dough and gently tucks the cloth back in."),
    ("I had an hour to figure out how Mom got those Sunday cinnamon rolls to melt in your mouth.",
     "Clara at the floury wooden counter with a jar of cinnamon and the book.",
     "She opens the jar, breathes in slowly and closes her eyes with a small smile."),
    ("Every batch I made tasted almost right, but the middle always crumbled when I pulled it apart.",
     "Clara beside a cooling rack of cinnamon rolls, soft amber oven light.",
     "She breaks a roll apart and watches dry crumbs tumble through her fingers."),
    ("I found the recipe by the little crescent of butter her thumb had left beside the baking time.",
     "The open book on the counter, a translucent butter stain on the yellowed paper.",
     "Clara turns a delicate page and follows the curve of the stain with her thumb."),
    ("When I laid my thumb over hers, I could almost feel her hand guiding mine across the page.",
     "Clara leaning over the open book, her fingertips resting on the old butter stain.",
     "She blinks slowly as tears gather, then presses her palm flat against the page."),
    ("Then the book shifted in my hands, and I heard that little rattle again beneath the brown leather.",
     "The book resting across Clara's palms with its worn brown spine facing the camera.",
     "Clara tips the book sideways and raises it to her ear, eyebrows lifting."),
    ("I gave it a gentle shake, expecting a loose button or maybe a coin to fall into my apron.",
     "Clara holding the book above her butter-yellow apron in the pool of golden light.",
     "She gives the book a gentle shake and looks down as flour settles on her apron."),
    ("Only flour fell out, but a corner of the cloth lining had lifted just enough to catch my nail.",
     "A tiny curled edge of fabric inside the back cover beside Clara's floury fingers.",
     "She brushes flour away and carefully slips her fingernail beneath the curled fabric."),
    ("I eased the fabric back and found a tiny pocket sewn with the same blue thread Mom used on my apron.",
     "Clara bent over the counter, a narrow seam hidden beneath the brown fabric lining.",
     "She slowly peels the lining back, revealing the opening of a shallow stitched pocket."),
    ("My fingers started shaking as I drew out a sealed envelope and recognized my name in my mother's handwriting.",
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
