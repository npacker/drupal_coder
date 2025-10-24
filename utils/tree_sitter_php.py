import os
from tree_sitter import Language, Parser

# Build once (run the script the first time)
def build_php_lang():
    so_path = os.path.expanduser("~/tree_sitter_php.so")
    if not os.path.exists(so_path):
        Language.build_library(
            # Output .so
            so_path,
            # Path(s) to the language repository
            ["tree-sitter-php"]
        )
    return Language(so_path, "php")

PHP_LANGUAGE = build_php_lang()
parser = Parser()
parser.set_language(PHP_LANGUAGE)
