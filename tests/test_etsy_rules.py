from src.core.models import ListingJSON
from src.core.schema import fix_etsy_listing


def test_fix_etsy_listing_constraints():
    listing = ListingJSON(
        title='x'*200,
        description=' hi ',
        tags=['a'*50]*20,
        materials=[],
        flaws=[],
        category_hints=[],
    )
    fixed = fix_etsy_listing(listing)
    assert len(fixed.title) <= 140
    assert len(fixed.tags) == 13
    assert all(len(t) <= 20 for t in fixed.tags)
    assert len(fixed.materials) >= 1
    assert len(fixed.flaws) >= 1
