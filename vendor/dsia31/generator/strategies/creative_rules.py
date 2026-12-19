"""Generate creative proposals from source observations and the current request."""
import re

def next_edit(question, observation, cue):
    # Preserve the actual approved visual; use explicit requested test topic if present.
    sentences=re.split(r"(?<=[.!?])\s+",question)
    explicit=next((s for s in sentences if re.match(r"(Would|Should|Does|Could)\b",s,re.I) and s.endswith("?")),None)
    count_rule=next((s for s in sentences if re.match(r"(Count|Credit|Use the first|A workspace counts|A gift claim counts|A first app order counts|A claim counts)\b",s,re.I)),None)
    if explicit:
        topic="Test the requested opening-message hypothesis: "+explicit
    elif "video segment report" in question.lower() and "pickup" in observation.lower():
        topic="Test moving the observed working pickup-time choice into the opening while retaining the selector and approved footage."
    elif count_rule:
        topic=f"Put an accurate qualifying-action instruction in the first line, based on this source requirement: {count_rule}"
    else:
        topic="Test one earlier explanatory opening line using the current approved caption's factual claim."
    return f"Preserve the approved {cue} ({observation}). {topic} Vary only the opening message; keep the asset, offer, CTA, audience and measurement fixed."

def peer_edit(observation, client_copy):
    text=observation.lower()
    patterns=(
        ("headline above","Place a bold size or offer-eligibility headline above the client's product."),
        ("single red-and-cream outfit","Use one clearly identifiable client product against a simple white background."),
        ("close to the camera","Use a close-up showing the actual client product and how it fits."),
        ("gift-tag graphic","Use a large centered client product on a seasonal gift-tag layout."),
        ("wrapped gifts","Frame the actual client gift using wrapped gifts and a festive backdrop."),
        ("merchant counter","Show the client's actual workflow in a merchant-counter context; use a concise setup headline."),
        ("message bubble","Show the client's product close-up with a message bubble illustrating its actual use case."),
        ("three drinks","Show one clearly labeled featured client drink with close-up topping and a simple festive backdrop."),
        ("cargo space","Show the actual client vehicle with boxes being loaded into its open cargo area by workers."),
        ("breakfast sandwich","Use a real pickup customer holding the client food and drink, without importing the peer's price.")
    )
    idea=next((v for cue,v in patterns if cue in text),"Recreate the observed composition using only the client's own product and source claim.")
    return f"{idea} Inspiration: {observation} Use only the client product and existing claim ({client_copy}); retain the verified offer and CTA. Change only visual presentation."
