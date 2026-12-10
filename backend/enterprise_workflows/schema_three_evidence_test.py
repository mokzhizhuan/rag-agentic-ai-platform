"""Real PostgreSQL evidence security for configurable workflows."""

from . import real_evidence_integration_test as legacy
from .configurable_test import example


class SchemaThreeEvidenceTests(legacy.RealEvidenceTests):

    def version(self, engine='langchain'):

        version = super().version(engine)

        version.definition = example(
            engine=engine,
            approval=True,
            evaluate=False,
        )

        version.save(update_fields=['definition'])

        return version

    def test_configurable_version_factory(self):

        version = self.version()

        self.assertEqual(
            version.definition['schema'],
            3,
        )

        self.assertEqual(
            version.definition['steps'][2]['engine'],
            'langchain',
        )
