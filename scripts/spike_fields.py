import pandas as pd
from demoparser2 import DemoParser

demo = r"C:\Users\Dima\demolab\spike_out\1-7d60ecc6-5362-45ae-bfb6-16a38d6dd6ab-1-1.dem"
p = DemoParser(demo)

rounds = p.parse_event("round_end")
print("round_end:")
print(rounds.head(10).to_string())
print(rounds["winner"].value_counts().to_string())

hdr = p.parse_header()
print("header keys:", hdr)

hurts = p.parse_event("player_hurt")
print("hurt cols:", list(hurts.columns))
print(hurts.head(3)[["attacker_steamid", "user_steamid", "dmg_health", "weapon", "total_rounds_played"]].to_string())

deaths = p.parse_event("player_death")
print("deaths dtypes:", deaths.dtypes.to_dict())
print("n deaths:", len(deaths), "n rounds:", rounds["total_rounds_played"].max() if "total_rounds_played" in rounds else "?")
