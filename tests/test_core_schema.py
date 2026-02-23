from src.core.models import RunResult
from src.core.schema import validate_run_result


def test_validate_run_result_errors_when_missing_listing():
    rr = RunResult(run_id='x')
    ok, errs = validate_run_result(rr)
    assert ok is False
    assert 'missing listing' in errs
