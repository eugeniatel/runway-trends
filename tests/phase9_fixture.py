"""Synthetic collection histories using the paired-event evidence and review flow."""

from unittest.mock import patch

from runway_core import evidence
from .phase8_fixture import PairFixture


class HistoryFixture(PairFixture):
    def show(self, house, year, traits, *, season="PF", line="RTW", positioning="women",
             event_id=None, **metadata):
        """Build one reviewed show. Supply a distinct ID for another show in the same year."""
        if event_id is None:
            event_id = f"{house}-{year}"
        for count, basis in (("verified_total", "total_basis"), ("sequence_gaps", "gap_basis")):
            if count in metadata:
                metadata.setdefault(basis, None if metadata[count] is None else "Synthetic history")

        # The population snapshot must already contain these facts when the
        # first roster is frozen. Updating them afterwards would stale it.
        intake = evidence.intake

        def register(db, packet):
            event = dict(packet["event"], house=house, year=year, season=season,
                         line=line, positioning=positioning, **metadata)
            return intake(db, dict(packet, event=event))

        with patch.object(evidence, "intake", register):
            return self.event(event_id, traits)
