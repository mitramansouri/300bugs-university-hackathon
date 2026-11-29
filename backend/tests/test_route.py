import pytest

from app.pipeline.route import RouteError, parse_route_csv


def test_parses_points_and_ignores_extra_columns():
    pts = parse_route_csv("t,X,Y\n0,0,0\n1,5,0\n\n2,5,3\n")
    assert pts == [(0, 0), (5, 0), (5, 3)]


def test_bad_value_names_the_line():
    with pytest.raises(RouteError, match="Route line 3"):
        parse_route_csv("x,y\n0,0\nabc,1\n")


def test_missing_header():
    with pytest.raises(RouteError, match="header"):
        parse_route_csv("0,0\n1,1\n")


def test_needs_two_points():
    with pytest.raises(RouteError, match="at least 2"):
        parse_route_csv("x,y\n0,0\n")
