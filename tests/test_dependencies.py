"""Offline integration checks for the libraries used by the CLI.

Only the downloaded embedding model is substituted in CLI tests. PDF parsing,
text splitting, FAISS, and persistent Chroma operations use real dependencies.
"""

import importlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import chromadb
from click.testing import CliRunner
import numpy as np
from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject, DictionaryObject, NameObject,
)


class OfflineEmbeddings:
    def __init__(self, *args, **kwargs):
        pass

    def encode(self, texts, **kwargs):
        def vector(text):
            return [float(text.lower().count(word) + 1)
                    for word in ("database", "document", "query", "local")]
        if isinstance(texts, str):
            return np.array(vector(texts), dtype=np.float32)
        return np.array([vector(text) for text in texts], dtype=np.float32)


class DependencyIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.root = Path(cls.directory.name)
        # Import the actual ML stack before replacing model downloads.
        import sentence_transformers
        cls.home_patch = patch.object(Path, "home", return_value=cls.root)
        cls.model_patch = patch.object(
            sentence_transformers, "SentenceTransformer", OfflineEmbeddings,
        )
        cls.home_patch.start()
        cls.model_patch.start()
        cls.app = importlib.import_module("aikame")
        cls.files = importlib.import_module("utils.crud_files")
        cls.constants = importlib.import_module("utils.constants").Constants

    @classmethod
    def tearDownClass(cls):
        cls.model_patch.stop()
        cls.home_patch.stop()
        cls.directory.cleanup()

    def setUp(self):
        if self.constants.collection.count():
            self.files.documentStore.delete_all()

    def test_text_ingestion_query_persistence_and_deletion(self):
        path = self.root / "notes.txt"
        path.write_text("A local database stores document embeddings for a query.")
        store = self.files.documentStore
        store.add_document(path)
        self.assertEqual(store.list_documents(), [str(path)])
        client = chromadb.PersistentClient(
            path=str(self.constants.parent_path / "chromadb"),
        )
        collection = client.get_collection("documents-testing")
        self.assertGreater(collection.count(), 0)
        results = collection.query(
            query_embeddings=[OfflineEmbeddings().encode("database").tolist()],
            n_results=1,
        )
        self.assertIn("local database", results["documents"][0][0])
        store.delete_document(path)
        self.assertEqual(store.list_documents(), [])
        self.assertEqual(collection.count(), 0)

    def test_pdf_extraction_and_ingestion(self):
        path = self.root / "document.pdf"
        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=300)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 30 250 Td (A local PDF document) Tj ET")
        page[NameObject("/Contents")] = stream
        writer.write(path)
        self.assertIn("A local PDF document",
                      self.files.parse_and_extract_text(str(path)))
        self.files.documentStore.add_document(path)
        results = self.constants.collection.get(include=["documents"])
        self.assertTrue(any("A local PDF document" in text
                            for text in results["documents"]))

    def test_cli_commands(self):
        runner = CliRunner()
        for args, expected in [(["--help"], "load_files"),
                               (["hello", "Aatir"], "Hello, Aatir!")]:
            result = runner.invoke(self.app.cli, args)
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertIn(expected, result.output)
        path = self.root / "cli.txt"
        path.write_text("A document for the local database.")
        result = runner.invoke(self.app.cli, ["load_files", str(path)])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Files loaded: 1", result.output)
        result = runner.invoke(self.app.cli, ["show_files"])
        self.assertIn(str(path), result.output)
        result = runner.invoke(self.app.cli, ["remove_file", str(path)])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.files.documentStore.list_documents(), [])

    def test_faiss_round_trip(self):
        import faiss
        vectors = np.array([[1, 0], [0, 1]], dtype=np.float32)
        index = faiss.IndexFlatL2(2)
        index.add(vectors)
        path = str(self.root / "test.index")
        faiss.write_index(index, path)
        restored = faiss.read_index(path)
        _, positions = restored.search(vectors[:1], 1)
        self.assertEqual(positions.tolist(), [[0]])


class EmbeddingStackTests(unittest.TestCase):
    def test_local_sentence_transformer_encode(self):
        """Exercise actual torch/transformers inference without a model download."""
        from sentence_transformers import SentenceTransformer
        from sentence_transformers.sentence_transformer import modules as models
        from transformers import BertConfig, BertModel, BertTokenizer
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            vocab = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]",
                     "local", "database", "document", "query"]
            (path / "vocab.txt").write_text("\n".join(vocab) + "\n")
            BertTokenizer(vocab_file=str(path / "vocab.txt")).save_pretrained(path)
            BertModel(BertConfig(
                vocab_size=len(vocab), hidden_size=16,
                num_hidden_layers=1, num_attention_heads=2,
                intermediate_size=32,
            )).save_pretrained(path)
            transformer = models.Transformer(str(path), max_seq_length=16)
            model = SentenceTransformer(modules=[
                transformer, models.Pooling(16),
            ], device="cpu")
            vectors = model.encode(["local database", "document query"])
            self.assertEqual(vectors.shape, (2, 16))
            self.assertTrue(np.isfinite(vectors).all())


if __name__ == "__main__":
    unittest.main()
