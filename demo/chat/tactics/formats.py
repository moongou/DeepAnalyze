"""Shared upload/backup format contract; no executable or macro formats."""
TEXT_FORMATS = frozenset(('.txt','.md','.csv','.tsv','.html','.htm','.xhtml'))
OFFICE_FORMATS = frozenset(('.doc','.rtf','.ppt','.pptx','.xls','.xlsx','.odt','.ods','.odp'))
EXTENSIONS = TEXT_FORMATS | OFFICE_FORMATS | {'.pdf','.docx','.ofd','.eid'}
TEXT_PREVIEW_FORMATS = TEXT_FORMATS | {'.ofd'}
