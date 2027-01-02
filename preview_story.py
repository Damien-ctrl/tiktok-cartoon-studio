"""Authored, offline-only demonstration of the shot contract."""

# Optional beats expand the short cut without changing the ending.
SCENES = """wide|A red mitten slides toward the gap between two pier boards.|Mira drops to both knees.|Her lower eyelid tightens.|Her fingertips pin the wool just short of the gap.|A ferry beam crosses the boards.|Skim at plank level.|The little mitten is safe. Its owner is gone.|The last ferry had already pulled away from shore.
close|Mira kneels under a puddle of copper light.|She settles back on one heel.|Her left brow lifts.|She flips the cuff to expose a sewn yellow star.|The lamp glints on wet thread.|Arc around her wrist.|She recognizes her brother’s stitching.|I know that crooked star. That one belongs to Kit.
wide|A small boy stands behind the departing ferry rail.|Kit leans out over the lower bar.|His nose wrinkles against the spray.|He raises one bare hand beside its red mittened twin.|A cold band of light cuts across his knuckles.|Tilt up from the wake.|Mira spots him across the water.|He’d promised to bring both mittens home this time.
ots|Mira faces the ferry across a widening strip of sea.|She plants both boots and winds up.|One eye narrows to judge distance.|She squeezes the mitten into a ball against her shoulder.|Spray interrupts the beam.|Push past Kit’s blurred shoulder.|She stops before throwing.|No. Even my best throw would fall short.
close|The wool ball rests against Mira’s shoulder.|Her shoulders drop a fraction.|She follows a flutter with her pupils.|A yellow kite tail brushes her wrist.|Yellow silk warms her cheek.|Rack focus from wool to silk.|Her free hand closes on the tail.|Then the wind gave my sleeve a little tug.
wide|A folded diamond kite lies beside a mooring post.|Mira braces one boot on the post.|Her lips press into a line.|She snaps the bamboo crossbar into its notch.|Sunset fills the yellow sail.|Crane up as the sail opens.|Its paper belly is taut.|Dad had built that kite for the two of us.
close|The cuff lies over the kite’s lower spar.|Mira hunches close to her work.|Her pupils track the knot.|She ties the cuff to the short release cord.|The sail shades her hands gold.|Slide along the bamboo.|The mitten hangs under the kite.|One loose knot would have to do the trick.
ots|Kit watches from behind the blue rail.|He presses his chest to the bar.|His frown unknots.|His mittened hand points at the sail.|A reflected wave lights his chin.|Pan from Mira’s shoulder to Kit.|He understands the plan.|You’re really going to fly it all the way here?
wide|Mira holds the kite high at the pier edge.|She strides right into the gust.|Her eyes widen at the pull.|The spool spins between her palms.|The sail catches a strip of sun.|Track right alongside her.|The kite lifts above the pier.|For one perfect second it flew straight toward him.
close|The line catches on a splinter in the post.|Mira folds forward suddenly.|Her upper lip twitches.|The spool jerks against her thumb.|The sail shadow races back over her.|Whip down to the snag.|The string is stuck fast.|Then the old pier took hold of the string.
wide|The yellow kite dips toward the foam.|Kit crouches behind the rail.|His brows pinch together.|He hooks one arm around a stanchion.|The sail loses its golden glow.|Follow the dive from deck height.|The mitten skims a wave.|Kit went so quiet I could hear the paper crackle.
close|The line hums against the wood.|Mira leans in sideways.|Her jaw sets.|She slips a brass hairpin beneath the line.|The pin flashes in the low sun.|Push in along the pin.|The string springs free.|My best hairpin stayed behind in that old post.
wide|The freed line trails over the water.|Mira rocks back onto both heels.|Her cheeks lift.|She feeds the spool one arm’s length.|The yellow paper lights up again.|Rise with the kite.|It clears the rail by inches.|Just a little farther. Hold your hands out now.
ots|The mitten swings in front of Kit.|Kit shifts onto his toes.|He blinks away a salty drop.|His bare fingers slip inside the cuff.|Deck light paints a thin amber edge.|Follow the cuff over his shoulder.|His fingers are inside.|He caught it exactly the way we’d practised.
close|The release cord stretches above Kit’s wrist.|He pulls his elbow to his ribs.|His tongue peeks out in concentration.|The slipknot opens and the cord falls away.|A cloud clears the sun.|Tilt down with his elbow.|The mitten stays on his hand.|One tug. The kite let go before he did.
wide|The empty kite rises between the pier and ferry.|Mira steadies the spool against her hip.|Her smile falters.|She turns her own bare palm upward.|The ferry slips into blue shade.|Pull back above the post.|Kit sees her shiver.|I’d left my own gloves at home that morning.
close|Kit holds two red mittens up to his face.|He cups them around his breath.|His eyes crinkle into a smile.|He presses the two yellow stars together.|Warm light pools between his palms.|Push gently toward the stars.|A small heart forms between his thumbs.|Mira, hold your hands up where I can see!
wide|Two small silhouettes face each other across the water.|Mira lifts her arms to mirror Kit.|Her eyes shine as she smiles.|She loops the spool over her wrist and shapes a heart.|The kite glows between their hands.|Pull slowly back along the string.|Their two hearts frame the same golden kite.|My hands were still cold. I held them up anyway.""".splitlines()


def sample(ctx):
    spec=ctx["plan"]
    n=spec["count"]
    part=ctx["part_number"]
    total=ctx["total_parts"]
    profiles={
        "Mira":dict(face="round cheeks, notch in left brow",skin_tone="deep brown",eye_color="hazel",hair="black coils in two puffs",outfit="teal oilskin, navy trousers, mustard boots",accessories="brass hairpin until the line comes free"),
        "Kit":dict(face="heart-shaped face, button nose",skin_tone="deep brown",eye_color="umber",hair="short tight black curls",outfit="orange duffel coat, navy shorts, blue boots",accessories="red wool mittens with yellow stars, one missing at first")}
    p=dict(title="The Last Ferry"+(f" {part}" if total>1 else ""),series_title="Crossing",
           premise="A sister uses a kite to deliver a lost mitten.",moral_theme="Reciprocity",
           hook="How do you return a mitten to a moving ferry?",
           caption=f"Would you trust a paper kite over open water?{' Part '+str(part) if total>1 else ''}",
           hashtags=["#Animation","#Siblings","#ShortFilm","#StoryTime","#Kite"],
           cast={"Mira":"Mira, 12, tall older sister.","Kit":"Kit, 7, her younger brother."},
           voice_preferences={"Mira":"en-US-JennyNeural","Kit":"en-US-GuyNeural"},
           visual_profiles=profiles,outline=["The siblings solve a problem across the water."]*total,
           sets={"Pier":"Weathered pier left, blue ferry rail right. Preserve left-to-right travel."},
           environment_profiles={"Pier":dict(
               architecture="Open timber landing on paired iron piles",
               dimensions="18 m long, 3 m wide, boards 15 cm across",
               geography="West bank facing the ferry channel, lighthouse on the far headland",
               entrances="Boardwalk enters left, open water beyond the right end",
               windows="No pier windows, three square cabin windows on ferry",
               furniture="Slatted bench on shore end, iron mooring post at outer corner",
               materials="Salt-bleached pine, pitted black iron, chipped blue enamel",
               palette="Slate water, honey timber, cobalt ferry",
               background="White lighthouse above a dark basalt ridge",
               camera_axis="South of crossing, pier left, ferry right",
               light_direction="Low amber backlight from west, cold reflected fill",
               time_of_day="Sunset",weather="Gusty and clear after rain",
               props="Red mitten at plank gap, folded yellow kite at post")},shots=[])
    selected=list(range(18))
    for skip in (7,10,3,15,4):
        if len(selected)>n:
            selected.remove(skip)
    for j,index in enumerate(selected):
        camera,pose,body,face,prop,light,move,result,line=SCENES[index].split("|")
        actors=["Kit"] if index in (2,7,10,13,14,16) else ["Mira"]
        if camera=="ots" or index==17:
            actors=["Mira","Kit"]
        speaker="Kit" if index in (7,16) else "Mira" if index in (1,3,12) else "NARRATOR"
        base=dict(camera=camera,pose=pose,blocking=body,expression=face,prop=prop,lighting=light,
                  camera_move=move,outcome=result,actors=actors,speaker=speaker,line=line,
                  location="Pier",sound=("Sparse felt piano","Rising broken chords","A suspended chord","Warm piano resolution")[min(3,index//5)])
        # Longer offline tests separate anticipation, contact and reaction.
        count=(j+1)*n//len(selected)-j*n//len(selected)
        phases=[(move,prop,line)]
        if count>=2:
            phases.insert(0,("Ease in from eye level.",body,pose))
        if count>=3:
            phases.append(("Hold on the change of expression.",face,body))
        if count>=4:
            phases.append(("Widen to show the consequence.",result,result))
        for k,(direction,action,words) in enumerate(phases):
            p["shots"].append(dict(base,camera_move=direction,line=words,speaker=speaker if words==line else "NARRATOR",
                                    motion=f"{direction} {action} {light}"))
    changes={
        0:"Mira holds the recovered red mitten, folded yellow kite at post",
        5:"Open yellow kite by Mira, red mitten in her hand",
        6:"Mitten secured to kite spar, spool in Mira’s hand",
        8:"Kite aloft with mitten, spool in Mira’s hand",
        9:"Kite line snagged on mooring post, mitten attached",
        11:"Hairpin lodged in post, line free, mitten still on kite",
        14:"Kit wears both mittens, empty kite aloft, hairpin in post",
    }
    for index,shot in enumerate(selected):
        if shot in changes:
            p["shots"][(index+1)*n//len(selected)-1]["end_changes"]={"props":changes[shot]}
    if total>1:
        p["shots"][0]["scene_changes"]={"props":p["environment_profiles"]["Pier"]["props"]}
        p["shots"][0]["line"]=f"On crossing {part}, a mitten slipped toward the sea."
        p["shots"][0]["blocking"]+=f" Crossing {part}."
    return p
