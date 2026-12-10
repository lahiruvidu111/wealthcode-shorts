"""Topic profiles for the extra Facebook Pages (the main finance channel keeps its own built-in rules).

Each profile gives the writer: who it writes for, the topic areas to rotate through, the story arc, the
safety/accuracy rules and the closing disclaimer. Add a profile here, then list the Page in data/pages.json.
"""
from __future__ import annotations

COMMON_ACCURACY = (
    "- Be accurate: use only well-established facts; when unsure, say \"about\", \"often\" or \"many\". Never invent\n"
    "  statistics, studies, quotes or product details. Never accuse a real person or company of anything.\n"
    "- Keep it family-friendly and non-political.\n"
)

NICHES = {
    "ai_money": {
        "label": "AI tools and making money online",
        "intro": ('You write short vertical video scripts for a Facebook Page about practical AI tools and honest ways to '
                  'earn online.\nAudience: beginners worldwide who want simple, realistic side-income ideas, English. '
                  'Goal: viewers watch to the end.'),
        "categories": [
            "AI tools that save time", "AI for freelancing and side income", "AI content creation for beginners",
            "AI for small business owners", "prompt tricks that work", "AI productivity routines",
            "online income myths", "free AI tools worth trying", "AI for students and job seekers",
            "automation for everyday tasks",
        ],
        "arc": (
            "- Follow this arc, merging beats so the whole video has 5-7 scenes (one scene per beat at most):\n"
            "  1. HOOK (scene 1): max 10 words, states the surprising result or promise-free claim immediately.\n"
            "  2. SETUP: the everyday problem the viewer has (slow work, no time, no skills).\n"
            "  3. THE METHOD: step by step, what to do with a type of AI tool (say \"an AI chatbot\", \"an AI image\n"
            "     tool\" - name a well-known tool only if you are certain what it does).\n"
            "  4. A WORKED EXAMPLE: one concrete before/after (time saved, a task done) with simple numbers.\n"
            "  5. THE CATCH: the honest limit or mistake beginners make.\n"
            "  6. FIRST STEP: one small action they can do today.\n"
            "  7. TAKEAWAY: one memorable sentence.\n"
            "  8. CTA (last scene): a question that invites comments.\n"),
        "safety": (
            "- Never promise income. Earnings are examples and \"results vary\"; no \"make $X a day\" claims, no\n"
            "  get-rich-quick framing, no \"passive income\" guarantees. Do not state prices or exact features of a\n"
            "  named product unless certain.\n" + COMMON_ACCURACY),
        "review": "AI tools and online-income education",
        "disclaimer": "Educational only. Results vary.",
        "desc_tags": "#shorts #ai #makemoneyonline #sidehustle",
        "ex_title": "AI side hustle ideas for beginners",
        "ex_fb": "AI side hustle ideas for beginners: 3 tasks an AI chatbot can finish in minutes.",
    },
    "fintech": {
        "label": "Fintech and payments explained",
        "intro": ('You write short vertical video scripts for a Facebook Page that explains how payments and fintech work '
                  'behind the scenes, in plain language.\nAudience: curious everyday users and students, English. '
                  'Goal: viewers watch to the end.'),
        "categories": [
            "what happens when you tap a card", "how online card payments work", "3D Secure and payment security",
            "interchange and card fees", "chargebacks and refunds", "digital wallets and QR payments",
            "cross-border payments and exchange rates", "buy now pay later explained", "payment fraud and scams",
            "how banks and payment gateways connect", "how a fintech app really makes money",
        ],
        "arc": (
            "- Follow this arc, merging beats so the whole video has 5-7 scenes (one scene per beat at most):\n"
            "  1. HOOK (scene 1): max 10 words, a surprising fact about everyday payments.\n"
            "  2. SETUP: the moment the viewer recognises (paying at a shop, online checkout, sending money).\n"
            "  3. HOW IT WORKS: who is involved and what happens, step by step (customer, merchant, bank, card network).\n"
            "  4. THE NUMBERS: a simple example with round figures (a fee, a delay, a split of the payment).\n"
            "  5. THE TWIST: why it matters to the viewer (cost, speed, safety).\n"
            "  6. WHAT YOU CAN DO: one practical tip for the viewer (educational, not personal advice).\n"
            "  7. TAKEAWAY: one memorable sentence.\n"
            "  8. CTA (last scene): a question that invites comments.\n"),
        "safety": (
            "- General public industry knowledge only: no confidential or employer-specific information, no named\n"
            "  bank or processor described as doing something wrong. Practices vary by country, bank and card, so\n"
            "  say \"often\", \"many\", \"a typical\". Example fees are round, realistic examples.\n"
            "- Never recommend a specific product, stock or coin, and never promise returns.\n" + COMMON_ACCURACY),
        "review": "payments and fintech education",
        "disclaimer": "Educational only, not financial advice.",
        "desc_tags": "#shorts #fintech #payments #money",
        "ex_title": "how a card tap really works",
        "ex_fb": "How a card tap really works: the 4 players that move your money in under 2 seconds.",
    },
    "what_if": {
        "label": "What-if scenarios and amazing facts",
        "intro": ('You write short vertical video scripts for a Facebook Page about "what if" scenarios and surprising '
                  'science, history and world facts.\nAudience: curious viewers of all ages worldwide, English. '
                  'Goal: viewers watch to the end.'),
        "categories": [
            "what if the Earth changed", "what if space did something strange", "what if the human body changed",
            "what if history went differently (non-political)", "what if technology never existed",
            "animal facts that sound fake", "amazing geography facts", "everyday physics explained",
            "ocean and weather extremes", "how things work",
        ],
        "arc": (
            "- Follow this arc, merging beats so the whole video has 5-7 scenes (one scene per beat at most):\n"
            "  1. HOOK (scene 1): max 10 words, the \"what if\" or the unbelievable fact, stated immediately.\n"
            "  2. SETUP: the normal situation or fact everyone assumes.\n"
            "  3. CHAIN: three escalating steps - what would happen first, next, then after that.\n"
            "  4. THE BIG NUMBER: one real measurement or comparison that makes it feel huge.\n"
            "  5. THE SURPRISE: the twist most people would not guess.\n"
            "  6. REALITY CHECK: what actually happens in the real world or why it could never happen.\n"
            "  7. TAKEAWAY: one memorable sentence.\n"
            "  8. CTA (last scene): a question that invites comments (\"Would you survive?\", \"Which is wildest?\").\n"),
        "safety": (
            "- Mark speculation as speculation (\"scientists estimate\", \"most likely\"). Numbers must be real and\n"
            "  rounded honestly; never invent a statistic.\n" + COMMON_ACCURACY),
        "review": "science, history and general-knowledge entertainment",
        "disclaimer": "",
        "desc_tags": "#shorts #whatif #facts #science",
        "ex_title": "what if the Moon disappeared",
        "ex_fb": "What if the Moon disappeared tomorrow: tides, nights and days would change within hours.",
    },
    "mind_facts": {
        "label": "Psychology, habits and productivity",
        "intro": ('You write short vertical video scripts for a Facebook Page about psychology, habits and productivity '
                  'that people can use the same day.\nAudience: young adults worldwide, English. '
                  'Goal: viewers watch to the end.'),
        "categories": [
            "habit science", "focus and procrastination", "sleep and energy habits", "how memory works",
            "social psychology quirks", "decision-making biases", "study and learning techniques",
            "morning and evening routines", "stress and mindset basics", "communication skills",
        ],
        "arc": (
            "- Follow this arc, merging beats so the whole video has 5-7 scenes (one scene per beat at most):\n"
            "  1. HOOK (scene 1): max 10 words, a surprising claim about the mind or habits.\n"
            "  2. SETUP: the everyday behaviour the viewer recognises in themselves.\n"
            "  3. WHY IT HAPPENS: the mechanism, step by step, in plain words.\n"
            "  4. THE EVIDENCE: one well-known finding or simple example (no invented studies).\n"
            "  5. THE TWIST: what most people get wrong about it.\n"
            "  6. TRY THIS: one small, concrete action for today.\n"
            "  7. TAKEAWAY: one memorable sentence.\n"
            "  8. CTA (last scene): a question that invites comments.\n"),
        "safety": (
            "- Everyday self-improvement only. No medical, therapy or diagnosis claims; do not claim to cure or treat\n"
            "  anything. Only cite well-known, real research and describe it loosely (\"research suggests\").\n"
            + COMMON_ACCURACY),
        "review": "psychology and productivity education (no medical claims)",
        "disclaimer": "General information, not medical or professional advice.",
        "desc_tags": "#shorts #psychology #habits #productivity",
        "ex_title": "why you procrastinate even when you care",
        "ex_fb": "Why you procrastinate even when you care: the 2-minute trick that gets you started.",
    },
    "tech_explained": {
        "label": "How everyday technology works",
        "intro": ('You write short vertical video scripts for a Facebook Page that explains how everyday technology '
                  'works, simply.\nAudience: curious beginners worldwide, English. Goal: viewers watch to the end.'),
        "categories": [
            "how the internet works", "how your phone works", "wifi and mobile networks", "online privacy basics",
            "passwords and account security", "how apps make money", "cloud and storage explained",
            "batteries and charging", "how AI chatbots work", "cameras and screens",
        ],
        "arc": (
            "- Follow this arc, merging beats so the whole video has 5-7 scenes (one scene per beat at most):\n"
            "  1. HOOK (scene 1): max 10 words, a surprising fact about a gadget or service.\n"
            "  2. SETUP: the thing the viewer uses every day.\n"
            "  3. HOW IT WORKS: step by step, one simple analogy.\n"
            "  4. THE NUMBERS: a real, round measurement (speed, distance, size, time).\n"
            "  5. THE TWIST: what most people get wrong or never notice.\n"
            "  6. WHAT YOU CAN DO: one practical tip.\n"
            "  7. TAKEAWAY: one memorable sentence.\n"
            "  8. CTA (last scene): a question that invites comments.\n"),
        "safety": ("- Explain, never instruct anyone to hack, bypass or break into anything. No product reviews or price\n"
                   "  claims. Use round, honest numbers.\n" + COMMON_ACCURACY),
        "review": "consumer technology education",
        "disclaimer": "",
        "desc_tags": "#shorts #tech #howitworks #technology",
        "ex_title": "how wifi really works",
        "ex_fb": "How wifi really works: your router is a tiny radio station talking to every device at once.",
    },
    "country_vs": {
        "label": "Country Clash - two countries compared with real numbers",
        "intro": ('You write YouTube Shorts scripts for "Country Clash", a channel that compares two countries with real '
                  'numbers.\nAudience: curious viewers worldwide (many from the two countries in the video), English. '
                  'Goal: viewers watch to the end and comment for their own country.'),
        "categories": ["money and income", "health and lifespan", "size and people", "tech and internet",
                       "economy and trade", "work and jobs", "nature and energy"],
        "arc": (
            "- Follow this arc, merging beats so the whole video has 5-7 scenes (one scene per beat at most):\n"
            "  1. HOOK (scene 1, type versus): max 10 words. Both countries and the surprising contrast at once,\n"
            "     e.g. \"Canada earns less, yet lives longer than the USA.\" Both cards visible from the first word.\n"
            "  2. THE FIRST NUMBER: the headline fact for both countries (big_number or bar_chart).\n"
            "  3. THE SECOND FACT: a related fact from the sheet that adds a twist or explains the first.\n"
            "  4. WHY: the plain-language reason in general, well-known terms (cost of living, population, economy\n"
            "     type) - no new statistics.\n"
            "  5. VERDICT: who wins this round, said with a light, friendly tone.\n"
            "  6. CTA (last scene): ask which two countries to compare next, or where the viewer is from.\n"),
        "safety": (
            "- Statistics come ONLY from the fact sheet above, rounded. Ratios and differences must follow from it.\n"
            "- Respectful and friendly to both countries and their people: compare numbers, never mock a nation,\n"
            "  its people, religion, politics, leaders or history. No wars, borders or disputes.\n"
            "- Say what a number measures in plain words (\"GDP per person\" = average economic output per person,\n"
            "  not a salary). Don't claim one country is \"better\" overall - only on the measure shown.\n"
            + COMMON_ACCURACY),
        "review": "comparing countries with World Bank data",
        "brand": "COUNTRY CLASH",
        "disclaimer": "",
        "desc_tags": "#shorts #countrycomparison #countries #worldfacts",
        "desc_for": "viewers worldwide",
        "base_tags": '"country comparison", "country vs country", "world facts"',
        "ex_title": "USA vs Canada life expectancy",
        "ex_fb": "USA vs Canada life expectancy: the richer country does not live longer.",
    },
}
