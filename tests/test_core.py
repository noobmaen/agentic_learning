from pathlib import Path

from learn import classify, normalize


def test_math_normalization_meets_in_the_middle():
    a = set(normalize.tokens(r"$\pi_1(S^1) \cong \mathbb{Z}$"))
    b = set(normalize.tokens("pi_1 of S1"))
    assert "pi_1" in a
    assert "pi_1" in b or "pi" in b
    assert "s1" in a
    assert "s1" in b
    assert "isomorphic" in a
    assert "z" in a


def test_flat_is_punctuation_insensitive():
    assert normalize.flat("the “Snake Lemma.”") == "the snake lemma"
    assert normalize.flat("The  Snake—Lemma!") == "the snake lemma"


def test_classification_from_filename_not_layout():
    c = classify.classify(Path("topology/ma-inf-1323-computational-topology/exercises/sheet03.pdf"))
    assert c.topic == "topology"
    assert c.course == "ma-inf-1323-computational-topology"
    assert c.course_code == "ct"
    assert c.kind == "exercise"
    assert c.sheet == 3
    assert c.canonical.endswith("exercises/sheet03.pdf")

    loose = classify.classify(Path("topology/Week 4 exercises.pdf"))
    assert loose.kind == "exercise"
    assert loose.sheet == 4


def test_book_goes_to_books_bucket():
    c = classify.classify(Path("topology/hatcher_algebraic_topology.pdf"))
    assert c.kind == "reference"
    assert c.canonical == "topology/books/hatcher_algebraic_topology.pdf"


def test_course_code_drops_module_number_and_generic_words():
    assert classify.course_code("MA-INF 1323 - Computational Topology") == "ct"
    assert classify.course_code("MA-INF 4111 - Principles of Machine Learning") == "ml"


def test_solution_files_classified_sealed():
    c = classify.classify(Path("topology/ma-inf-1323-computational-topology/exercises/sheet03-solutions.pdf"))
    assert c.kind == "solution"
