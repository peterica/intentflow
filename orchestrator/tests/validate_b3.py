#!/usr/bin/env python3
"""
B3 Implementation Validation Script

Validates the B3 implementation without requiring all runtime dependencies.
Checks:
- Module syntax and structure
- Class definitions
- Method signatures
- Type hints
- Docstrings
"""

import ast
import sys
from pathlib import Path
from typing import List, Dict, Tuple


class B3Validator:
    """Validates B3 implementation files"""

    def __init__(self, orchestrator_path: Path):
        self.path = orchestrator_path
        self.results: List[Tuple[str, bool, str]] = []

    def validate_file_syntax(self, filename: str) -> bool:
        """Validate Python syntax of a file"""
        filepath = self.path / filename
        try:
            with open(filepath, 'r') as f:
                ast.parse(f.read(), filename=filename)
            self.results.append((f"{filename} syntax", True, "Valid Python syntax"))
            return True
        except SyntaxError as e:
            self.results.append((f"{filename} syntax", False, f"Syntax error: {e}"))
            return False
        except FileNotFoundError:
            self.results.append((f"{filename} syntax", False, "File not found"))
            return False

    def validate_class_structure(self, filename: str, expected_classes: List[str]) -> bool:
        """Validate that expected classes exist"""
        filepath = self.path / filename
        try:
            with open(filepath, 'r') as f:
                tree = ast.parse(f.read())

            classes = [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]

            missing = set(expected_classes) - set(classes)
            if missing:
                self.results.append((
                    f"{filename} classes",
                    False,
                    f"Missing classes: {missing}"
                ))
                return False

            self.results.append((
                f"{filename} classes",
                True,
                f"Found: {', '.join(expected_classes)}"
            ))
            return True

        except Exception as e:
            self.results.append((f"{filename} classes", False, str(e)))
            return False

    def validate_methods(self, filename: str, class_name: str, expected_methods: List[str]) -> bool:
        """Validate that expected methods exist in a class"""
        filepath = self.path / filename
        try:
            with open(filepath, 'r') as f:
                tree = ast.parse(f.read())

            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name == class_name:
                    methods = [m.name for m in node.body if isinstance(m, ast.FunctionDef)]
                    missing = set(expected_methods) - set(methods)

                    if missing:
                        self.results.append((
                            f"{class_name} methods",
                            False,
                            f"Missing: {missing}"
                        ))
                        return False

                    self.results.append((
                        f"{class_name} methods",
                        True,
                        f"Found {len(methods)} methods"
                    ))
                    return True

            self.results.append((f"{class_name} methods", False, "Class not found"))
            return False

        except Exception as e:
            self.results.append((f"{class_name} methods", False, str(e)))
            return False

    def validate_docstrings(self, filename: str) -> bool:
        """Check if module and classes have docstrings"""
        filepath = self.path / filename
        try:
            with open(filepath, 'r') as f:
                tree = ast.parse(f.read())

            # Check module docstring
            has_module_doc = ast.get_docstring(tree) is not None

            # Check class docstrings
            class_docs = 0
            total_classes = 0
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    total_classes += 1
                    if ast.get_docstring(node):
                        class_docs += 1

            coverage = (class_docs / total_classes * 100) if total_classes > 0 else 100

            self.results.append((
                f"{filename} docstrings",
                coverage >= 80,
                f"Module: {'✓' if has_module_doc else '✗'}, Classes: {class_docs}/{total_classes} ({coverage:.0f}%)"
            ))
            return coverage >= 80

        except Exception as e:
            self.results.append((f"{filename} docstrings", False, str(e)))
            return False

    def validate_type_hints(self, filename: str) -> bool:
        """Check if functions have type hints"""
        filepath = self.path / filename
        try:
            with open(filepath, 'r') as f:
                tree = ast.parse(f.read())

            total_funcs = 0
            typed_funcs = 0

            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    # Skip private methods
                    if node.name.startswith('_') and not node.name.startswith('__'):
                        continue

                    total_funcs += 1
                    # Check if has return annotation or parameter annotations
                    has_annotations = (
                        node.returns is not None or
                        any(arg.annotation is not None for arg in node.args.args)
                    )
                    if has_annotations:
                        typed_funcs += 1

            coverage = (typed_funcs / total_funcs * 100) if total_funcs > 0 else 100

            self.results.append((
                f"{filename} type hints",
                coverage >= 70,
                f"{typed_funcs}/{total_funcs} functions ({coverage:.0f}%)"
            ))
            return coverage >= 70

        except Exception as e:
            self.results.append((f"{filename} type hints", False, str(e)))
            return False

    def print_results(self):
        """Print validation results"""
        print("\n" + "="*70)
        print("B3 IMPLEMENTATION VALIDATION RESULTS")
        print("="*70 + "\n")

        passed = 0
        failed = 0

        for check, success, message in self.results:
            status = "✅ PASS" if success else "❌ FAIL"
            print(f"{status} | {check:<40} | {message}")

            if success:
                passed += 1
            else:
                failed += 1

        print("\n" + "="*70)
        print(f"SUMMARY: {passed} passed, {failed} failed out of {passed + failed} checks")
        print("="*70 + "\n")

        return failed == 0


def main():
    """Run B3 validation"""
    orchestrator_path = Path(__file__).parent.parent

    validator = B3Validator(orchestrator_path)

    print("Starting B3 implementation validation...\n")

    # Validate syntax
    validator.validate_file_syntax("vector_search.py")
    validator.validate_file_syntax("intent_loader.py")
    validator.validate_file_syntax("svc_vector.py")
    validator.validate_file_syntax("tests/test_vector_search.py")
    validator.validate_file_syntax("tests/test_integration_b3.py")

    # Validate class structures
    validator.validate_class_structure("vector_search.py", ["VectorSearchEngine", "SearchResult"])
    validator.validate_class_structure("intent_loader.py", ["IntentLoader"])
    validator.validate_class_structure("svc_vector.py", ["VectorService"])

    # Validate VectorSearchEngine methods
    validator.validate_methods(
        "vector_search.py",
        "VectorSearchEngine",
        ["__init__", "_connect", "search", "search_with_reranking", "health_check", "close"]
    )

    # Validate IntentLoader methods
    validator.validate_methods(
        "intent_loader.py",
        "IntentLoader",
        ["__init__", "load_from_yaml", "create_schema", "index_intent", "index_all", "get_stats"]
    )

    # Validate VectorService methods
    validator.validate_methods(
        "svc_vector.py",
        "VectorService",
        ["__init__", "search", "search_with_reranking", "render_reply", "health_check"]
    )

    # Validate documentation
    validator.validate_docstrings("vector_search.py")
    validator.validate_docstrings("intent_loader.py")
    validator.validate_docstrings("svc_vector.py")

    # Validate type hints
    validator.validate_type_hints("vector_search.py")
    validator.validate_type_hints("intent_loader.py")
    validator.validate_type_hints("svc_vector.py")

    # Print results
    all_passed = validator.print_results()

    if all_passed:
        print("✅ All validation checks passed!")
        print("\nB3 implementation is structurally sound and ready for runtime testing.")
        return 0
    else:
        print("❌ Some validation checks failed.")
        print("\nPlease review the failures above.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
