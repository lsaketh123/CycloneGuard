"""
utils/offline_responses.py — Keyword-matched static responses for offline Granite mode.

Covers the most common cyclone/flood questions. Used when IBM watsonx.ai is unavailable.
Every response ends with the 112 emergency number and mausam.imd.gov.in link.
"""

OFFLINE_RESPONSES: list[tuple[list[str], str]] = [
    (
        ["evacuate", "evacuation", "leave", "run", "escape", "go now", "move out", "how to leave", "exit"],
        "EVACUATE IMMEDIATELY if instructed by local authorities. Move to higher ground or the "
        "nearest relief shelter. Do not wait — take essential documents, medicines, and food for "
        "3 days. Never cross flooded roads or streams. ☎ 112 (emergency) | mausam.imd.gov.in"
    ),
    (
        ["shelter", "where to go", "safe place", "relief camp", "camp", "where can i go", "safe location", "nearest shelter"],
        "Move to the nearest government relief shelter or community hall on higher ground. "
        "Use the Shelters page in this app to find registered shelters near you. "
        "Bring identification documents, medicines, and drinking water. ☎ 112 | mausam.imd.gov.in"
    ),
    (
        ["trapped", "stuck", "stranded", "help", "sos", "rescue me", "flood water rising", "drowning",
         "i am trapped", "need help", "please help", "cant move", "can't move", "need rescue", "mayday",
         "flood inside", "water inside", "roof", "surrounded by water"],
        "CALL 112 IMMEDIATELY — this is India's national emergency number. "
        "Also contact NDRF at 011-24363260. If you cannot call, signal from the highest point "
        "in the building. Do not attempt to swim through floodwater. ☎ 112 | ☎ NDRF: 011-24363260"
    ),
    (
        ["prepare", "preparation", "before cyclone", "what to pack", "emergency kit",
         "how to prepare", "getting ready", "what should i do", "precautions", "safety tips", "checklist"],
        "Before a cyclone: Store 3 days of drinking water and non-perishable food. "
        "Keep important documents in a waterproof bag. Charge all devices. "
        "Know your nearest shelter. Keep 112 saved on your phone. "
        "Follow official IMD warnings at mausam.imd.gov.in. ☎ 112"
    ),
    (
        ["after", "recovery", "flood water receded", "return home", "aftermath",
         "after the cyclone", "once it passes", "safe to return", "going back"],
        "After the cyclone passes: Wait for official all-clear before returning home. "
        "Do not enter floodwater — it may contain sewage or electrical hazards. "
        "Check structural safety before re-entering. Boil drinking water. "
        "Report damage to your district DDMA. ☎ 112 | mausam.imd.gov.in"
    ),
    (
        ["food", "water", "drinking", "supplies"],
        "During a cyclone: Drink only bottled or boiled water. Eat only sealed, "
        "non-perishable food. Avoid food that may have contacted floodwater. "
        "Contact local relief teams or NDRF if you need supplies. ☎ 112"
    ),
    (
        ["medical", "medicine", "injured", "sick", "hospital"],
        "For medical emergencies: Call 112 immediately. If roads are flooded, contact NDRF "
        "(011-24363260). Keep a 7-day supply of regular medicines in your emergency kit. "
        "Identify the nearest higher-ground medical facility before cyclone season. ☎ 112"
    ),
    (
        ["children", "elderly", "disabled", "special needs"],
        "People with special needs should be evacuated first. Contact your district DDMA "
        "or local rescue team early — before conditions worsen. "
        "Carry any necessary medicines and assistive equipment. ☎ 112"
    ),
    (
        ["wind", "speed", "category", "cyclone warning", "alert level"],
        "Cyclone wind speeds: Depression <64 km/h | Cyclonic Storm 64–88 km/h | "
        "Severe Cyclonic Storm 89–117 km/h | Very Severe ≥118 km/h | "
        "Extremely Severe ≥167 km/h. Follow official IMD category warnings. "
        "mausam.imd.gov.in | ☎ 112"
    ),
    (
        ["flood", "rain", "rainfall", "waterlogging", "inundation"],
        "During heavy flooding: Move to upper floors or higher ground. "
        "Avoid walking or driving through floodwater. Turn off electricity at the main switch. "
        "Listen to official radio broadcasts. Contact local DDMA or NDRF if trapped. ☎ 112"
    ),
]

DEFAULT_RESPONSE = (
    "For cyclone and flood safety, always follow official instructions from your local "
    "District Disaster Management Authority and India Meteorological Department. "
    "For immediate emergencies, call 112. "
    "Official cyclone warnings: mausam.imd.gov.in | NDRF: 011-24363260"
)

EMERGENCY_KEYWORDS = {
    "trapped", "stuck", "stranded", "help", "sos", "rescue",
    "flood water rising", "drowning", "emergency", "danger",
    "i am trapped", "need help", "please help", "cant move",
    "can't move", "need rescue", "mayday", "flood inside",
    "water inside", "surrounded by water",
}


def get_offline_response(message: str) -> str:
    msg_lower = message.lower()
    for keywords, response in OFFLINE_RESPONSES:
        if any(kw in msg_lower for kw in keywords):
            return response
    return DEFAULT_RESPONSE


def is_emergency_message(message: str) -> bool:
    msg_lower = message.lower()
    return any(kw in msg_lower for kw in EMERGENCY_KEYWORDS)
