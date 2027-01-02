"""Start the disposable demo with nine small projects, so Main's Group shows each kind of card."""
import time

import demo_host
import fixture
from studio import group

PLANETS = ["planet-ocean-takama", "planet-dune-v2", "planet-ringed-takama", "planet-banded-takama", "planet-cratered-takama", "planet-lagoon-v2"]
NAMES = {"night-ferry": "Night Ferry", "salt-flats": "Salt Flats", "violet-hour": "Violet Hour", "tidal-clock": "Tidal Clock",
         "slow-comet": "Slow Comet", "glass-orchard": "Glass Orchard", "moss-radio": "Moss Radio", "paper-lanterns": "Paper Lanterns",
         "still-harbor": "Still Harbor"}
SHADES = [(30, 40, 90), (200, 90, 60), (240, 200, 120), (90, 60, 130), (60, 120, 140)]


def projects():
    known = fixture.PROJECTS
    out = {}
    for n, (world, name) in enumerate(NAMES.items()):
        turn = SHADES[n % 5:] + SHADES[:n % 5]
        out[world] = known.get(world) or {"name": name, "planet": PLANETS[n % len(PLANETS)], "title": name.upper(),
                                          "brief": "A small study: one place, one light, one sound.", "colors": turn[:3], "refs": turn[1:4]}
    return out


def seed(s, world, folder):
    s.store.commit({"settings": {"group_visit": {"from": time.time() - 7200, "at": time.time() - 7200}}})
    pm, rel = "agt_pm_" + world.replace("-", "_"), folder.relative_to(s.vault).as_posix()
    s.register(pm, name=NAMES[world] + " PM", role="pm", world=world, provider="claude", session=pm, parent="agt_main")
    s.update(pm, grant=[rel])
    room = s.project_room(world)
    group.ensure(s)
    group.seen(s, {"thread": room, "seq": s.post(pm, room, "Something the owner has read.", to=["robin"])["seq"]})
    poster = rel + "/WIP/Takes/poster-v2.png"
    if world == "night-ferry":
        s.robin_read_report(s.report(pm, "Board pass 12\n\nEvery shot is on the board.", files=[rel + "/WIP/Takes/poster-v3.png"])["id"])
        s.report(pm, "The cut runs 42 seconds and every shot is graded.\n\n- Three seconds lets the lamp go out before the credits\n- Two keeps the pace",
                 files=[poster], needs="Does the last shot hold two seconds or three?")
        s.request_decision(pm, "Does the title come in before the horn or after it?", ["Before the horn", "After the horn"])
    elif world == "salt-flats":
        lights = [rel + "/WIP/Takes/poster-v1.png", rel + "/WIP/Takes/poster-v3.png"]
        s.robin_read_report(s.report(pm, "Two lights for the title card.", files=lights)["id"])
        s.request_decision(pm, "Which light goes on the title card?", ["Low sun", "Last light"], picks=lights)
    elif world == "violet-hour":
        s.request_decision(pm, "Is the narrator the sister or the neighbor?", ["The sister", "The neighbor"])
    elif world == "tidal-clock":
        s.report(pm, "The clock is ready to look at.\n\n- Follows the real tide table\n- Works without a network\n- Open: the color at night",
                 files=[poster])
    elif world == "slow-comet":
        s.report(pm, "Scene four is drawn. The comet now crosses behind the chimney, not over it.")
    elif world == "glass-orchard":
        s.report(pm, "The first orchard grows and moves.", files=[poster],
                 idea="Let the trees lose their leaves while nobody watches, so each visit finds a different garden.")
        s.post("agt_main", s._pair_thread(s.agent("agt_main"), s.agent(pm)), "Robin wants the orchard ready to show on Friday. What is the first thing you would cut?", to=[pm])
        s.post(pm, s._pair_thread(s.agent("agt_main"), s.agent(pm)), "The night version. The day one stands without it.", to=["agt_main"])
    elif world == "moss-radio":
        s.robin_post(room, "Could the first minute be only rain?")
    elif world == "still-harbor":
        s.update(pm, busy=True)
        s.step(pm, "drawing scene 4")


if __name__ == "__main__":
    fixture.PROJECTS = projects()
    demo_host.CREW = {w: ("agt_pm_" + w.replace("-", "_"),) * 3 for w in NAMES if w != "paper-lanterns"}
    demo_host.seed = seed
    demo_host.ANSWERS["Moss Radio PM"] = "Yes. The rain alone holds for seventy seconds before it asks for a voice."
    demo_host.commons_fixture.seed = lambda host: None
    demo_host.main()
