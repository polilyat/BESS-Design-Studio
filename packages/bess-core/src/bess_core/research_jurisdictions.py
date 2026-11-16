"""Trusted public authority domains and search terms, independent of project data."""

# Entries are (country code, search label, authority suffixes).
COUNTRIES = {
    ("au", "aus", "australia", "uc"): ("AU", "Australia", ("gov.au",)),
    ("nz", "nzl", "new zealand"): ("NZ", "New Zealand", ("govt.nz",)),
    ("uk", "gb", "gbr", "united kingdom", "vuong quoc anh"): ("GB", "United Kingdom", ("gov.uk",)),
    ("us", "usa", "united states", "united states of america", "hoa ky", "my"): ("US", "United States", ("gov",)),
    ("ca", "can", "canada"): ("CA", "Canada", ("canada.ca", "gc.ca")),
    ("sg", "sgp", "singapore"): ("SG", "Singapore", ("gov.sg",)),
}

AU_STATES = {
    ("western australia", "wa", "perth"): "wa",
    ("new south wales", "nsw", "sydney"): "nsw",
    ("victoria", "vic", "melbourne"): "vic",
    ("queensland", "qld", "brisbane"): "qld",
    ("south australia", "sa", "adelaide"): "sa",
    ("tasmania", "tas", "hobart"): "tas",
    ("northern territory", "nt", "darwin"): "nt",
    ("australian capital territory", "act", "canberra"): "act",
}


def profile(country, area):
    code, label, domains = next((value for aliases, value in COUNTRIES.items() if country in aliases), ("ALL", "", ()))
    state = next((value for aliases, value in AU_STATES.items() if area in aliases), "") if code == "AU" else ""
    return code, label, domains, state


def authority_host(host, domains, state=""):
    if not any(host == domain or host.endswith("." + domain) for domain in domains):
        return False
    if state and host.endswith(".gov.au"):
        area = host.split(".")[-3]
        return area == state or area not in AU_STATES.values()
    return True
