import json
from scripts import report as report_mod


def test_report_p95():
    assert report_mod.p95([1,2,3,4,5,6,7,8,9,10]) == 10
