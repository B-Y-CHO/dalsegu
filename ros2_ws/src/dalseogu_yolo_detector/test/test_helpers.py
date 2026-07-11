"""Tests for YOLO detector helper functions."""

from dalseogu_yolo_detector.yolo_event_detector import (
    normalize_model_names,
    parse_target_class_ids,
)

import pytest


def test_normalize_model_names_from_dict():
    """Model class names are normalized to int keys and string values."""
    assert normalize_model_names({'0': 'broken', 1: 'working'}) == {
        0: 'broken',
        1: 'working',
    }


def test_parse_target_class_ids_by_name_and_id():
    """Target class parsing accepts both names and numeric IDs."""
    names = {0: 'broken_streetlight', 1: 'working_streetlight'}
    assert parse_target_class_ids('broken_streetlight,1', names) == {0, 1}


def test_parse_target_class_ids_rejects_unknown_name():
    """Unknown target class names are rejected clearly."""
    with pytest.raises(ValueError, match='unknown target class name'):
        parse_target_class_ids('missing', {0: 'broken_streetlight'})
