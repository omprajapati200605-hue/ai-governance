INDUSTRIES = {
    "HR": "Human Resources",
    "Marketing": "Marketing and Advertising",
    "Research": "Scientific Research",
    "Customer Support": "Customer Support Services",
    "Accounting": "Financial Services",
}
CONTACT_NAMES = (
    "Alex Morgan", "Jordan Lee", "Taylor Kim", "Casey Patel", "Riley Chen",
    "Avery Brooks", "Cameron Diaz", "Quinn Rivera", "Jamie Parker", "Skyler Reed",
)
LOCATIONS = (
    "Austin, TX", "Denver, CO", "Madison, WI", "Portland, OR", "Raleigh, NC",
    "Toronto, ON", "Dublin, IE", "Melbourne, AU", "Pune, IN", "Singapore",
)
TIERS = ("Bronze", "Silver", "Gold", "Platinum")
STATUSES = ("Active", "Prospect", "On hold")


def dummy_client_profile(client_id: int, department_name: str) -> dict[str, str]:
    index = max(client_id - 1, 0)
    contact = CONTACT_NAMES[index % len(CONTACT_NAMES)]
    return {
        "industry": INDUSTRIES.get(department_name, "General Business"),
        "contact_name": contact,
        "contact_email": f"client-{client_id}@example.test",
        "phone": f"+1-202-555-{100 + index % 100:04d}",
        "location": LOCATIONS[index % len(LOCATIONS)],
        "account_tier": TIERS[index % len(TIERS)],
        "status": STATUSES[index % len(STATUSES)],
        "notes": f"Fictional demo profile for the {department_name} domain; no real client information.",
    }
