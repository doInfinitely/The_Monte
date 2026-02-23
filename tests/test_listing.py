from src.pipeline.listing import generate_listing
from src.core.models import PricingSummary


def test_listing_constraints():
    listing = generate_listing([{'name': 'x'*200, 'confidence': 0.2}], PricingSummary(recommended=12.0), [])
    assert len(listing.title) <= 140
    assert len(listing.tags) == 13
    assert all(len(t) <= 20 for t in listing.tags)
