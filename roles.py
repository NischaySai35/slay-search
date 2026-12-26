"""Role string -> what that reader needs. Known professions get intent words; any other role speaks for itself."""
import re

from textutil import STOP, stem, tokens

INTENTS = [
    (r"financ|cfo|account(?:ant|ing)|budget|billing|controller|treasur|economist", ["pricing", "billing cost free tier"],
     "pricing price prices cost costs billing billed charge charges fee fees free tier included budget invoice monthly spend"),
    (r"secur|ciso|infosec|risk|threat|soc analyst", ["security model isolation", "security encryption customer managed key", "data protection compliance"],
     "security secure isolation isolated isolate sandbox encryption encrypt encrypted key keys kms vulnerability patch compliance threat attack boundary protection hardening"),
    (r"engineer|develop|programmer|devops|sre\b|architect|cto|technical|software|platform", ["limits", "quotas memory cpu limits"],
     "limits limit memory cpu runtime api quota quotas configuration configure timeout concurrency architecture reference vcpu gib mb performance"),
    (r"legal|lawyer|counsel|attorney|paralegal|compliance", ["terms regulation", "compliance law"],
     "law legal regulation regulations terms compliance statute act liability contract court gdpr licence license"),
    (r"relief|disaster|emergency|humanitarian|crisis", ["disaster relief emergency feeding", "emergency field kitchen deployment"],
     "disaster relief emergency humanitarian feeding shelter deploy deployment field survivors response crisis meals red cross fema evacuation"),
    (r"festival|event|concert|catering|venue", ["event festival catering hire", "event catering rental vendors"],
     "event events festival festivals catering caterer hire rental rent vendor vendors temporary outdoor marquee crew guests stage"),
    (r"cooking|community|council|municipal|local official|public health|nutrition", ["community cooking class program", "teaching kitchen nutrition education"],
     "community cooking class classes course teaching teach education nutrition school program programme healthy residents neighbourhood council lessons"),
    (r"teach|educat|student|professor|school|instructor", ["guide for students", "teaching"],
     "lesson education students teaching curriculum course learn classroom explained introduction"),
    (r"market|sales|growth|brand", ["market customers", "case study"], "market customers campaign brand audience case study growth sales positioning"),
    (r"doctor|nurse|clinic|medical|health|patient|pharm", ["clinical guidance", "health safety"],
     "clinical patient patients health treatment dose safety guideline medical risk"),
    (r"procure|purchas|buyer|supply|operations|logistic", ["buying supplier specifications", "supplier price"],
     "supplier suppliers price specification lead time warranty contract delivery purchase order buy operations"),
    (r"research|scientist|analyst|journalist|academic", ["study data", "report statistics"],
     "study data results method survey report statistics evidence analysis dataset sources"),
]
_GENERIC = set("""coordinator planner manager officer official officials lead leader head director large small setting set up team member
person specialist senior junior chief staff worker owner running organizer organiser responsible someone professional expert user role
local open""".split())


class Role:
    def __init__(self, role):
        self.name = (role or "").strip()
        self.asks, self.terms, self.wants = [], set(), ()
        if not self.name:
            return
        words = [w for w in re.findall(r"[A-Za-z][\w'-]+", self.name) if w.lower() not in _GENERIC and w.lower() not in STOP]
        self.own = {stem(w) for w in words}
        hits = [i for i in INTENTS if re.search(r"\b(?:" + i[0] + ")", self.name, re.I)]
        for _, asks, terms in hits[:2]:
            self.asks += asks[: 3 if len(hits) == 1 else 2]
            self.terms |= {stem(t) for t in terms.split()}
        if len(hits) != 1 and words:
            self.asks.insert(0, " ".join(words[:4]))
        self.wants = tuple(dict.fromkeys([stem(w) for i in hits[:1] for w in i[2].split()] or sorted(self.own)))[:16]
        self.terms |= self.own

    def fit(self, title, url, text_tokens):
        """0..1: how much a page is about this reader's concern; title and URL count most."""
        if not self.terms:
            return 0.0
        head = set(tokens(title)) | {stem(t) for t in re.findall(r"[a-z]+", re.sub(r"^https?://[^/]+", "", url.lower()))}
        h = len(head & self.terms)
        n = len(text_tokens) or 1
        dens = sum(t in self.terms for t in text_tokens) / n
        wide = len(self.terms & set(text_tokens)) / min(12, len(self.terms))      # covers the concern, not one corner of it
        return min(1.0, 0.3 * min(h, 2) + min(0.2, dens * 3) + 0.25 * min(1, wide))
