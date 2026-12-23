# Copyright (C) 2020 Alexander Kabui
# Copyright (C) 2021 Bonface Munyoki
# Copyright (C) 2021, 2026 Zachary A. Sloan
# Copyright (C) 2022 Frederick Muriuki Muriithi
# Copyright (C) 2023 Arun Isaac
# Copyright (C) 2024 John Nduli

import unittest
import datetime
from unittest import mock

import gn2.wqflask.marker_regression.run_mapping as run_mapping
from gn2.wqflask.marker_regression.run_mapping import get_genofile_samplelist
from gn2.wqflask.marker_regression.run_mapping import geno_db_exists
from gn2.wqflask.marker_regression.run_mapping import write_input_for_browser
from gn2.wqflask.marker_regression.run_mapping import export_mapping_results
from gn2.wqflask.marker_regression.run_mapping import trim_markers_for_figure
from gn2.wqflask.marker_regression.run_mapping import get_perm_strata
from gn2.wqflask.marker_regression.run_mapping import get_chr_lengths


class AttributeSetter:
    def __init__(self, obj):
        for k, v in obj.items():
            setattr(self, k, v)


class MockGroup(AttributeSetter):

    def get_genofiles(self):
        return [{"location": "~/genofiles/g1_file", "sample_list": ["S1", "S2", "S3", "S4"]}]


class TestRunMapping(unittest.TestCase):
    def setUp(self):

        self.group = MockGroup(
            {"genofile": "~/genofiles/g1_file", "name": "GP1_", "species": "Human"})
        chromosomes = {
            "3": AttributeSetter({
                "name": "C1",
                "length": "0.04"
            }),
            "4": AttributeSetter({
                "name": "C2",
                "length": "0.03"
            }),
            "5": AttributeSetter({
                "name": "C4",
                "length": "0.01"
            })
        }
        self.dataset = AttributeSetter(
            {"fullname": "dataset_1", "group": self.group, "type": "ProbeSet"})

        self.chromosomes = AttributeSetter({"chromosomes": lambda cur: chromosomes})
        self.trait = AttributeSetter(
            {"symbol": "IGFI", "chr": "X1", "mb": 123313, "display_name": "Test Name"})

    def tearDown(self):
        self.dataset = AttributeSetter(
            {"group": {"location": "~/genofiles/g1_file"}})

    def test_get_genofile_samplelist(self):

        results_1 = get_genofile_samplelist(self.dataset)
        self.assertEqual(results_1, ["S1", "S2", "S3", "S4"])
        self.group.genofile = "~/genofiles/g2_file"
        result_2 = get_genofile_samplelist(self.dataset)
        self.assertEqual(result_2, [])

    @staticmethod
    def _script_db(mock_db, fetchone_side_effect):
        """Point run_mapping's database_connection at a scripted cursor."""
        cursor = mock.MagicMock()
        cursor.fetchone.side_effect = fetchone_side_effect
        conn = mock.MagicMock()
        conn.cursor.return_value.__enter__.return_value = cursor
        mock_db.return_value.__enter__.return_value = conn
        return cursor

    @mock.patch("gn2.wqflask.marker_regression.run_mapping.get_setting",
                mock.Mock(return_value="sql://test"))
    @mock.patch("gn2.wqflask.marker_regression.run_mapping.database_connection")
    def test_geno_db_absent(self, mock_db):
        """No GenoFreeze for the group: the marker links stay off"""
        self._script_db(mock_db, [None])

        self.assertEqual(
            geno_db_exists(self.dataset, [{"name": "MK1"}]), "False")

    @mock.patch("gn2.wqflask.marker_regression.run_mapping.get_setting",
                mock.Mock(return_value="sql://test"))
    @mock.patch("gn2.wqflask.marker_regression.run_mapping.database_connection")
    def test_geno_db_exists(self, mock_db):
        """Every linked marker is databased: links allowed"""
        self._script_db(mock_db, [(7,), (2,)])

        self.assertEqual(
            geno_db_exists(
                self.dataset, [{"name": "MK1"}, {"name": "MK2"}]),
            "True")

    @mock.patch("gn2.wqflask.marker_regression.run_mapping.get_setting",
                mock.Mock(return_value="sql://test"))
    @mock.patch("gn2.wqflask.marker_regression.run_mapping.database_connection")
    def test_geno_db_missing_marker(self, mock_db):
        """Markers over the tolerance disable every link"""
        markers = [{"name": "MK%d" % i} for i in range(10)]
        cursor = self._script_db(mock_db, [(7,), (7,)])   # 3 of 10 missing

        self.assertEqual(geno_db_exists(self.dataset, markers), "False")
        # freeze lookup plus one batch: no point reading further
        self.assertEqual(cursor.execute.call_count, 2)
        presence_sql = cursor.execute.call_args_list[1][0][0]
        # a GenoXRef row without GenoData rows cannot make a scatterplot
        self.assertIn("GenoData", presence_sql)
        self.assertIn("GenoXRef.GenoFreezeId", presence_sql)

    @mock.patch("gn2.wqflask.marker_regression.run_mapping.get_setting",
                mock.Mock(return_value="sql://test"))
    @mock.patch("gn2.wqflask.marker_regression.run_mapping.database_connection")
    def test_geno_db_small_gap_keeps_links(self, mock_db):
        """One missing marker is tolerated: every BXD-derived group has one"""
        markers = [{"name": "MK%d" % i} for i in range(10)]
        self._script_db(mock_db, [(7,), (9,)])            # 1 of 10 missing

        self.assertEqual(geno_db_exists(self.dataset, markers), "True")

    @mock.patch("gn2.wqflask.marker_regression.run_mapping.get_setting",
                mock.Mock(return_value="sql://test"))
    @mock.patch("gn2.wqflask.marker_regression.run_mapping.database_connection")
    def test_geno_db_tolerance_boundary(self, mock_db):
        """Exactly the tolerance keeps the links, anything over drops them"""
        markers = [{"name": "MK%d" % i} for i in range(5)]

        self._script_db(mock_db, [(7,), (4,)])            # 1 of 5 = 20%
        self.assertEqual(geno_db_exists(self.dataset, markers), "True")

        self._script_db(mock_db, [(7,), (3,)])            # 2 of 5 = 40%
        self.assertEqual(geno_db_exists(self.dataset, markers), "False")

    @mock.patch("gn2.wqflask.marker_regression.run_mapping.get_setting",
                mock.Mock(return_value="sql://test"))
    @mock.patch("gn2.wqflask.marker_regression.run_mapping.database_connection")
    def test_geno_db_stops_once_over_tolerance(self, mock_db):
        """Several batches' worth of markers do not all get queried"""
        markers = [{"name": "MK%d" % i}
                   for i in range(run_mapping.GENO_DB_CHECK_BATCH + 10)]
        cursor = self._script_db(mock_db, [(7,), (0,)])

        self.assertEqual(geno_db_exists(self.dataset, markers), "False")
        self.assertEqual(cursor.execute.call_count, 2)

    @mock.patch("gn2.wqflask.marker_regression.run_mapping.get_setting",
                mock.Mock(return_value="sql://test"))
    @mock.patch("gn2.wqflask.marker_regression.run_mapping.database_connection")
    def test_geno_db_scans_every_batch_within_tolerance(self, mock_db):
        """A small gap spread over batches does not stop the count early"""
        markers = [{"name": "MK%d" % i}
                   for i in range(run_mapping.GENO_DB_CHECK_BATCH + 10)]
        cursor = self._script_db(
            mock_db, [(7,), (run_mapping.GENO_DB_CHECK_BATCH,), (9,)])

        self.assertEqual(geno_db_exists(self.dataset, markers), "True")
        self.assertEqual(cursor.execute.call_count, 3)

    @mock.patch("gn2.wqflask.marker_regression.run_mapping.get_setting",
                mock.Mock(return_value="sql://test"))
    @mock.patch("gn2.wqflask.marker_regression.run_mapping.database_connection")
    def test_geno_db_no_markers(self, mock_db):
        """Nothing to link, and no database round trip to make"""
        self.assertEqual(geno_db_exists(self.dataset, []), "False")
        self.assertFalse(mock_db.called)

    def test_trim_markers_for_figure(self):

        markers = [{
            "name": "MK1",
            "chr": "C1",
            "cM": "1",
            "Mb": "12000",
            "genotypes": [],
            "dominance":"TT",
            "additive":"VA",
            "lod_score":0.5
        },
            {
            "name": "MK2",
            "chr": "C2",
            "cM": "15",
            "Mb": "10000",
            "genotypes": [],
            "lod_score":0.7
        },
            {
            "name": "MK1",
            "chr": "C3",
            "cM": "45",
            "Mb": "1",
            "genotypes": [],
            "dominance":"Tt",
            "additive":"VE",
            "lod_score":1
        }]

        marker_2 = [{
            "name": "MK1",
            "chr": "C1",
            "cM": "1",
            "Mb": "12000",
            "genotypes": [],
            "dominance":"TT",
            "additive":"VA",
            "p_wald":4.6
        }]
        results = trim_markers_for_figure(markers)
        result_2 = trim_markers_for_figure(marker_2)
        expected = [
            {
                "name": "MK1",
                "chr": "C1",
                "cM": "1",
                "Mb": "12000",
                "genotypes": [],
                "dominance":"TT",
                "additive":"VA",
                "lod_score":0.5
            },
            {
                "name": "MK1",
                "chr": "C3",
                "cM": "45",
                "Mb": "1",
                "genotypes": [],
                "dominance":"Tt",
                "additive":"VE",
                "lod_score":1
            }

        ]
        self.assertEqual(results, expected)
        self.assertEqual(result_2, marker_2)

    def test_export_mapping_results(self):
        """test for exporting mapping results"""
        datetime_mock = mock.Mock(wraps=datetime.datetime)
        datetime_mock.now.return_value = datetime.datetime(
            2019, 9, 1, 10, 12, 12)

        markers = [{
            "name": "MK1",
            "chr": "C1",
            "cM": "1",
            "Mb": "12000",
            "genotypes": [],
            "dominance":"TT",
            "additive":"VA",
            "lod_score":3
        },
            {
            "name": "MK2",
            "chr": "C2",
            "cM": "15",
            "Mb": "10000",
            "genotypes": [],
            "lod_score":7
        },
            {
            "name": "MK1",
            "chr": "C3",
            "cM": "45",
            "Mb": "1",
            "genotypes": [],
            "dominance":"Tt",
            "additive":"VE",
            "lod_score":7
        }]

        with mock.patch("builtins.open", mock.mock_open()) as mock_open:

            with mock.patch("gn2.wqflask.marker_regression.run_mapping.datetime.datetime", new=datetime_mock):
                export_mapping_results(dataset=self.dataset, trait=self.trait, markers=markers,
                                       results_path="~/results", mapping_method="gemma", mapping_scale="physic",
                                       score_type="-logP", transform="qnorm",
                                       covariates="Dataset1:Trait1,Dataset2:Trait2",
                                       n_samples="100", vals_hash="")

                write_calls = [
                    mock.call('Time/Date: 09/01/19 / 10:12:12\n'),
                    mock.call('Population: Human GP1_\n'), mock.call(
                        'Data Set: dataset_1\n'),
                    mock.call('Trait: Test Name\n'),
                    mock.call('Trait Hash: \n'),
                    mock.call('N Samples: 100\n'),
                    mock.call('Mapping Tool: gemma\n'),
                    mock.call('Transform - Quantile Normalized\n'),
                    mock.call('Gene Symbol: IGFI\n'), mock.call(
                        'Location: X1 @ 123313 Mb\n'),
                    mock.call('Cofactors (dataset - trait):\n'),
                    mock.call('Trait1 - Dataset1\n'),
                    mock.call('Trait2 - Dataset2\n'),
                    mock.call('\n'), mock.call('Name,Chr,'),
                    mock.call('Mb,-logP'),
                    mock.call(',Additive'), mock.call(',Dominance'),
                    mock.call('\n'), mock.call('MK1,C1,'),
                    mock.call('12000,'), mock.call('3'),
                    mock.call(',VA'), mock.call(',TT'),
                    mock.call('\n'), mock.call('MK2,C2,'),
                    mock.call('10000,'), mock.call('7'),
                    mock.call('\n'), mock.call('MK1,C3,'),
                    mock.call('1,'), mock.call('7'),
                    mock.call(',VE'), mock.call(',Tt')
                ]
                mock_open.assert_called_once_with("~/results", "w+")
                filehandler = mock_open()
                filehandler.write.assert_has_calls(write_calls)

    @mock.patch("gn2.wqflask.marker_regression.run_mapping.random.choice")
    def test_write_input_for_browser(self, mock_choice):
        """test for writing input for browser"""
        mock_choice.side_effect = ["F", "i", "l", "e", "s", "x"]
        with mock.patch("builtins.open", mock.mock_open()) as mock_open:
            expected = ['GP1__Filesx_GWAS', 'GP1__Filesx_ANNOT']

            results = write_input_for_browser(
                this_dataset=self.dataset, gwas_results={}, annotations={})
            self.assertEqual(results, expected)

    def test_get_perm_strata(self):
        categorical_vars = ["C1", "C2", "W1"]
        used_samples = ["S1", "S2"]
        sample_list = AttributeSetter({"sample_attribute_values": {
            "S1": {
                "c1": "c1_value",
                "c2": "c2_value",
                "w1": "w1_value"
            },
            "S2": {
                "w1": "w2_value",
                "w2": "w2_value"
            },
            "S3": {

                "c1": "c1_value",
                "c2": "c2_value"
            },
        }})
        results = get_perm_strata(this_trait={}, sample_list=sample_list,
                                  categorical_vars=categorical_vars, used_samples=used_samples)
        self.assertEqual(results, [1, 1])

    def test_get_chr_length(self):
        """test for getting chromosome length"""
        cursor = mock.MagicMock()
        chromosomes = AttributeSetter({"chromosomes": self.chromosomes})
        dataset = AttributeSetter({"species": chromosomes})
        results = get_chr_lengths(
            mapping_scale="physic", mapping_method="reaper", dataset=dataset, qtl_results=[])
        chr_lengths = []
        for key, chromo in self.chromosomes.chromosomes(cursor).items():
            chr_lengths.append({"chr": chromo.name, "size": chromo.length})

        self.assertEqual(chr_lengths, results)

    def test_get_chr_length_genetic_scale_spans_each_chromosome(self):
        """On a genetic scale each chromosome is as long as its markers span.

        cM is the coordinate of record whenever the results carry it, and a
        genetic map is numbered from the start of the first chromosome, so a
        chromosome also reports where its band starts. Results with physical
        positions only (gemma never emits cM) stay in Mb, which is already
        relative to the start of its chromosome and needs no offset.
        """
        cursor = mock.MagicMock()
        chromosomes = AttributeSetter({"chromosomes": self.chromosomes})
        dataset = AttributeSetter({"species": chromosomes})

        # cM numbered per chromosome: every chromosome starts at its own zero
        per_chromosome_cm = [
            {"chr": "1", "Mb": "40.0", "cM": "0.0"},
            {"chr": "1", "Mb": "80.0", "cM": "5.0"},
            {"chr": "2", "Mb": "30.0", "cM": "0.0"},
            {"chr": "2", "Mb": "60.0", "cM": "8.0"},
        ]
        self.assertEqual(
            get_chr_lengths(mapping_scale="morgan", mapping_method="rqtl_geno",
                            dataset=dataset, qtl_results=per_chromosome_cm),
            [{"chr": "1", "size": "5000000.0", "start": "0.0"},
             {"chr": "2", "size": "8000000.0", "start": "0.0"}])

        # cM numbered across the whole map: chromosome 2's markers are 5 cM
        # further along, so its band has to start there instead of at zero
        genome_wide_cm = [
            {"chr": "1", "cM": "0.0"},
            {"chr": "1", "cM": "5.0"},
            {"chr": "2", "cM": "5.0"},
            {"chr": "2", "cM": "13.0"},
        ]
        self.assertEqual(
            get_chr_lengths(mapping_scale="morgan", mapping_method="reaper",
                            dataset=dataset, qtl_results=genome_wide_cm),
            [{"chr": "1", "size": "5000000.0", "start": "0.0"},
             {"chr": "2", "size": "8000000.0", "start": "5000000.0"}])

        # No cM in the results (gemma): physical positions are used, and no
        # offset is reported because Mb starts at zero on each chromosome
        results_without_cm = [
            {"chr": "1", "Mb": "40.0"},
            {"chr": "1", "Mb": "80.0"},
            {"chr": "2", "Mb": "30.0"},
            {"chr": "2", "Mb": "60.0"},
        ]
        self.assertEqual(
            get_chr_lengths(mapping_scale="morgan", mapping_method="gemma",
                            dataset=dataset, qtl_results=results_without_cm),
            [{"chr": "1", "size": "80000000.0"},
             {"chr": "2", "size": "60000000.0"}])

    def test_get_chr_length_genetic_scale_keeps_symbolic_chromosomes(self):
        """Symbolic chromosome names survive the length calculation.

        The markers keep the names they are reported with (reaper reports X as
        "X", see qtlreaper_mapping.parse_reaper_output), and the figure looks a
        marker's chromosome up by name. Coercing non-numeric names to "20" left
        the X markers with no length entry to match, so chromosome X was
        missing from the genetic map.
        """
        cursor = mock.MagicMock()
        chromosomes = AttributeSetter({"chromosomes": self.chromosomes})
        dataset = AttributeSetter({"species": chromosomes})

        results = [
            {"chr": "1", "cM": "0.0"},
            {"chr": "1", "cM": "4.0"},
            {"chr": "X", "cM": "6.0"},
            {"chr": "X", "cM": "9.0"},
        ]
        self.assertEqual(
            get_chr_lengths(mapping_scale="morgan", mapping_method="reaper",
                            dataset=dataset, qtl_results=results),
            [{"chr": "1", "size": "4000000.0", "start": "0.0"},
             {"chr": "X", "size": "3000000.0", "start": "6000000.0"}])

        # Numeric names keep working, are still reported in numeric order, and
        # markers given out of order are grouped by name rather than by a
        # running maximum.
        numeric = [
            {"chr": 2, "cM": "10.0"},
            {"chr": 1, "cM": "0.0"},
            {"chr": 2, "cM": "14.0"},
            {"chr": 1, "cM": "3.0"},
        ]
        self.assertEqual(
            get_chr_lengths(mapping_scale="morgan", mapping_method="rqtl_geno",
                            dataset=dataset, qtl_results=numeric),
            [{"chr": "1", "size": "3000000.0", "start": "0.0"},
             {"chr": "2", "size": "4000000.0", "start": "10000000.0"}])
