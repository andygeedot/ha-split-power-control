import pytest


@pytest.fixture(autouse=True)
def _custom_integrations(request):
    names = request.fixturenames
    # The recorder has to be there before Home Assistant.
    if "recorder_mock" in names:
        # The test package inspects functions whose annotations use names imported for type checking only.
        from homeassistant.components import recorder
        from homeassistant.components.recorder import migration
        from homeassistant.helpers import recorder as recorder_helper
        from sqlalchemy.orm.session import Session

        migration.Recorder = recorder.Recorder
        recorder_helper.Session = Session
        request.getfixturevalue("recorder_mock")
    # Only the tests that use Home Assistant need it.
    if "hass" in names:
        request.getfixturevalue("enable_custom_integrations")
