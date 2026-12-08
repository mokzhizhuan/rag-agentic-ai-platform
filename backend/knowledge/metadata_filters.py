"""Allowlisted, conjunctive filters for an already authorized chunk queryset."""

_TEXT = {'filename': ('document__filename', 255),
         'worksheet': ('chunk_metadata__source__worksheet', 100),
         'section': ('chunk_metadata__source__section', 500)}
_ENUM = {'format': ('document__filename__iendswith', {'pdf','docx','txt','md','csv','xlsx'}),
         'chunking_strategy': ('document__chunking_strategy', {'standard','semantic','hierarchical'}),
         'ingestion_engine': ('document__ingestion_engine', {'custom','langchain','llamaindex'})}
_RANGE = {'page_min': 'page__gte', 'page_max': 'page__lte',
          'row_min': 'chunk_metadata__source__row__gte',
          'row_max': 'chunk_metadata__source__row__lte'}


def normalize_filters(filters):
    if filters is None:
        return {}
    if type(filters) is not dict or any(k not in _TEXT and k not in _ENUM and k not in _RANGE for k in filters):
        raise ValueError('Unknown or invalid metadata filter.')
    result = {}
    for key, value in filters.items():
        if key in _TEXT:
            if not isinstance(value, str) or not value.strip() or len(value) > _TEXT[key][1] or '\x00' in value:
                raise ValueError('Invalid metadata text filter.')
        elif key in _ENUM:
            if not isinstance(value, str) or value not in _ENUM[key][1]:
                raise ValueError('Invalid metadata enum filter.')
        elif type(value) is not int or not 1 <= value <= 2147483647:
            raise ValueError('Invalid metadata range filter.')
        result[key] = value
    for prefix in ('page', 'row'):
        if result.get(prefix+'_min', 1) > result.get(prefix+'_max', 2147483647):
            raise ValueError('Invalid metadata range order.')
    return result


def apply_metadata_filters(queryset, filters):
    """Never construct a fresh queryset or relax authorization."""
    values = normalize_filters(filters)
    for key, value in values.items():
        if key in _TEXT:
            lookup = _TEXT[key][0]
        elif key in _ENUM:
            lookup = _ENUM[key][0]
            if key == 'format':
                value = '.' + value
        else:
            lookup = _RANGE[key]
        queryset = queryset.filter(**{lookup: value})
    if 'row_min' in values or 'row_max' in values:
        # PostgreSQL JSONB comparisons order different JSON types differently.
        # Only numeric row metadata from the structured ingestion schema qualifies.
        from django.db.models import F, Func, CharField
        from django.db.models.fields.json import KeyTransform
        queryset = queryset.annotate(metadata_row_type=Func(
            KeyTransform('row', KeyTransform('source', F('chunk_metadata'))),
            function='jsonb_typeof', output_field=CharField())).filter(metadata_row_type='number')
    return queryset
