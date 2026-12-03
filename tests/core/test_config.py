from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import load_config

EXAMPLE_CONFIG = Path(__file__).parents[2] / "config.example.yaml"


def write_config(tmp_path, text):
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_example_config_is_valid():
    config = load_config(EXAMPLE_CONFIG)

    assert config.watched_folders


def test_defaults_fill_missing_settings(tmp_path):
    config = load_config(write_config(tmp_path, "watched_folders: [~/scripts]\n"))

    assert config.max_file_size_mb == 100
    assert ".git/" in config.ignore


def test_batch_defaults_fill_missing_batch_settings(tmp_path):
    config = load_config(write_config(tmp_path, "watched_folders: [~/scripts]\nwatcher_batch: {max_paths: 10}\n"))

    assert (config.watcher_batch.max_paths, config.watcher_batch.quiet_seconds) == (10, 2)


def test_missing_watched_folder_is_allowed(tmp_path):
    config = load_config(write_config(tmp_path, "watched_folders: [~/does/not/exist]\n"))

    assert config.watched_folders == [Path.home() / "does/not/exist"]


def test_home_is_expanded(tmp_path):
    config = load_config(write_config(tmp_path, "watched_folders: [~/scripts]\n"))

    assert config.watched_folders == [Path.home() / "scripts"]


@pytest.mark.parametrize(
    "text",
    [
        "watched_folders: []\n",
        "ignore: [.git/]\n",
        "watched_folders: [~/scripts]\nwatched_folder: [typo]\n",
        "watched_folders: [~/scripts]\nmax_file_size_mb: big\n",
        "watched_folders: [~/scripts]\nmax_file_size_mb: 0\n",
        "watched_folders: [~/scripts]\nfull_scan_interval_days: 0\n",
        "watched_folders: [scripts]\n",
        "watched_folders: [~/scripts]\ndatabase_path: kamaji.sqlite3\n",
        "watched_folders: [~/scripts]\nignore: ['foo\\']\n",
        "watched_folders: [~/scripts, ~/scripts/tools]\n",
        "watched_folders: [~/scripts, ~/scripts]\n",
        "watched_folders: [~/scripts]\nwatcher_batch: {quiet_seconds: 0}\n",
        "watched_folders: [~/scripts]\nwatcher_batch: {max_path: 10}\n",
        "watched_folders: [~/scripts]\nai: {url: 'http://example.com:11434'}\n",
        "watched_folders: [~/scripts]\nai: {url: 'https://127.0.0.1:11434'}\n",
        "watched_folders: [~/scripts]\nai: {max_cpu_percent: 0}\n",
        "watched_folders: [~/scripts]\ntopics: [{id: a, description: x}, {id: a, description: y}]\n",
        "watched_folders: [~/scripts]\ntopics: [{id: other, description: x}]\n",
        "watched_folders: [~/scripts]\ntopics: [{id: Data Stuff, description: x}]\n",
        "watched_folders: [~/scripts]\ntopics: [{id: ml, description: x, hints: [scikit-learn]}]\n",
        "watched_folders: [~/library/scripts]\nlibrary_path: ~/library\n",
        "watched_folders: [~/scripts]\npoll_folders: [~/tools]\n",
        "watched_folders: [~/scripts]\npoll_seconds: 1\n",
    ],
    ids=[
        "no watched folders",
        "watched folders missing",
        "unknown key",
        "wrong type",
        "size not positive",
        "interval not positive",
        "relative watched folder",
        "relative database path",
        "bad ignore pattern",
        "nested watched folders",
        "duplicate watched folders",
        "batch wait not positive",
        "unknown batch key",
        "AI on another computer",
        "AI not plain http",
        "AI CPU limit not positive",
        "duplicate topics",
        "topic named other",
        "topic not a folder name",
        "hint not a plain word",
        "watched folder inside the library",
        "poll folder not watched",
        "poll too often",
    ],
)
def test_invalid_config_is_rejected(tmp_path, text):
    with pytest.raises(ValidationError):
        load_config(write_config(tmp_path, text))


def test_nested_watched_folders_are_named(tmp_path):
    with pytest.raises(ValidationError, match="inside each other"):
        load_config(write_config(tmp_path, "watched_folders: [~/scripts/tools, ~/scripts]\n"))


def test_sibling_watched_folders_are_allowed(tmp_path):
    config = load_config(write_config(tmp_path, "watched_folders: [~/scripts, ~/scripts-old]\n"))

    assert len(config.watched_folders) == 2


def test_missing_file_says_what_to_do(tmp_path):
    with pytest.raises(FileNotFoundError, match=r"config\.example\.yaml"):
        load_config(tmp_path / "config.yaml")


def test_ai_is_off_and_topics_have_defaults(tmp_path):
    config = load_config(write_config(tmp_path, "watched_folders: [~/scripts]\n"))

    assert config.ai.enabled is False
    assert "data-processing" in [topic.id for topic in config.topics]
