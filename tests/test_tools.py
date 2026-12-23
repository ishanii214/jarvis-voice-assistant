from concurrent.futures import ThreadPoolExecutor

import pytest

from tools.document_search import search_documents
from tools.local_store import StoreError, list_items, save_email_draft, save_reminder


@pytest.fixture
def docs(tmp_path):
    (tmp_path / "leave.txt").write_text(
        "Employees get 18 days of paid leave.\n\nSick leave needs a note.",
        encoding="utf-8",
    )
    (tmp_path / "office.txt").write_text("The WiFi is Office-Guest.", encoding="utf-8")
    (tmp_path / "ignored.md").write_text("WiFi", encoding="utf-8")
    return tmp_path


@pytest.fixture
def store(tmp_path):
    return tmp_path / "data" / "items.json"


def test_search_returns_best_paragraph_with_file_name(docs):
    best = search_documents("How many days of paid leave?", docs)[0]
    assert best.file_name == "leave.txt"
    assert best.text == "Employees get 18 days of paid leave."


def test_search_reads_only_txt_files(docs):
    assert [r.file_name for r in search_documents("wifi", docs)] == ["office.txt"]


def test_search_limit(docs):
    assert len(search_documents("leave", docs, limit=1)) == 1


@pytest.mark.parametrize("query", ["zebra", "", "what is the"])
def test_search_without_matches(docs, query):
    assert search_documents(query, docs) == []


def test_search_missing_folder(tmp_path):
    with pytest.raises(FileNotFoundError):
        search_documents("wifi", tmp_path / "missing")


def test_sample_docs_are_searchable():
    assert search_documents("wifi password")[0].file_name == "office_guide.txt"


def test_save_and_list(store):
    save_reminder("Call Zoë", "2026-12-24 17:00", path=store)
    save_email_draft("Sam", "Hi", "Hello", path=store)
    assert [i["type"] for i in list_items(path=store)] == ["reminder", "email_draft"]
    assert list_items("reminder", store)[0]["text"] == "Call Zoë"


def test_list_before_anything_is_saved(store):
    assert list_items(path=store) == []


def test_empty_content_is_rejected(store):
    with pytest.raises(ValueError):
        save_reminder(" ", path=store)
    with pytest.raises(ValueError):
        save_email_draft("Sam", "Hi", "", path=store)
    assert not store.exists()


@pytest.mark.parametrize("content", ["{broken", '{"not": "a list"}'])
def test_damaged_store_is_never_overwritten(store, content):
    store.parent.mkdir()
    store.write_text(content, encoding="utf-8")
    with pytest.raises(StoreError):
        save_reminder("Call bank", path=store)
    assert store.read_text(encoding="utf-8") == content


def test_parallel_saves_are_all_kept(store):
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda i: save_reminder(f"r{i}", path=store), range(20)))
    assert len(list_items(path=store)) == 20
