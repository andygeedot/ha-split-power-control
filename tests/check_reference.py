"""Compare the controller with the author's original (private) one. Usage: check_reference.py <reference.py>"""

import importlib.util
import random
import sys

sys.path.insert(0, "custom_components/split_power_control")
from controller import Inputs, Profile, new_state, step  # noqa: E402

spec = importlib.util.spec_from_file_location("ref", sys.argv[1])
ref = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ref)
KEYS = dict(
    rf="room_avg",
    pf="power_avg",
    i="trim",
    bias="bias",
    sd="carry",
    rampe="ramp",
    modus_ts="mode_ts",
    kick_ts="kick_ts",
    abtau_ts="defrost_ts",
    tau_ts="strain_ts",
    sperr_ts="no_stop_ts",
    aufheizen="boosting",
    steuert="active",
    auto_ts="quiet_ts",
    ziel="target_power",
    ff="demand",
    hk="factor",
    befehl="command",
    luefter="fan",
)
MODE = {"p": "stopped", "1": "quiet", "m": "strong"}
rng = random.Random(1)
n = bad = 0
for run in range(400):
    a, s, t = dict(ref.START), new_state(), 1_000_000
    room, p, ta, pm, fan, soll = 21.0, 180.0, rng.uniform(-10, 14), 3, "medium", 21.0
    for _ in range(600):
        t += 60 if rng.random() > 0.004 else rng.choice([300, 700, 1200])
        room = min(max(room + rng.gauss(0, 0.05), soll - 3), soll + 1.5)
        p = max(p + rng.gauss(0, 12), 5) if rng.random() > 0.01 else rng.choice([10, 110, 180, 300, 600, 1200])
        ta += rng.gauss(0, 0.03)
        if rng.random() < 0.03:
            pm = rng.choice([0, 1, 2, 3, 5])
        if rng.random() < 0.02:
            fan = rng.choice(["auto", "medium", "medium", "auto", "high"])
        if rng.random() < 0.003:
            soll = rng.choice([19.0, 20.0, 21.0, 21.5])
        e = dict(
            ts=t,
            soll=soll,
            b=round(room, 2),
            p=round(p, 1),
            pm=pm,
            fan=fan,
            ta=round(ta, 1),
            schalter=rng.random() > 0.01,
            pause_ok=rng.random() > 0.1,
            tag=(t // 30000) % 2 == 0,
            kap=True,
            grund="" if rng.random() > 0.005 else "x",
        )
        a = ref.schritt(e, a)
        s = step(
            Inputs(
                ts=t,
                target=soll,
                room=e["b"],
                power=e["p"],
                stage=pm,
                fan=fan,
                outdoor=e["ta"],
                enabled=e["schalter"],
                may_stop=e["pause_ok"],
                day=e["tag"],
                may_switch_fan=True,
                reason=e["grund"],
            ),
            s,
            Profile(),
        )
        n += 1
        diff = {
            k: (a[k], s[v])
            for k, v in KEYS.items()
            if a[k] != s[v] and not (isinstance(a[k], float) and abs(a[k] - s[v]) < 1e-9)
        }
        if MODE[a["modus"]] != s["mode"]:
            diff["mode"] = (a["modus"], s["mode"])
        if diff:
            bad += 1
            if bad < 6:
                print(run, diff)
            break
print(n, "minutes compared,", bad, "runs with a difference")
sys.exit(bool(bad))
