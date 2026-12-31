"""The Stock page is built from the same stock movements and the same rules as the stock figures already on the other pages."""
import pandas as pd

from app.bi import core, pages


def _page(model, filters=None):
    return pages.build("stock", filters or {}, model)


def _kpi(p, key):
    return next(k for k in p["kpis"] if k["id"] == key)["value"]


def test_levels_agree_with_the_low_stock_alert_of_the_overview(model):
    p, low = _page(model), model.low_stock()
    assert _kpi(p, "out") + _kpi(p, "low") == len(low)                                    # same "under 3 units" products
    assert _kpi(p, "out_selling") == int(((low.qty <= 0) & (low.sold30 > 0)).sum())      # same "best sellers out of stock"
    lv = model.stock_levels()
    assert _kpi(p, "in_stock") + _kpi(p, "out") == len(lv) == lv.ProductId.nunique()
    assert _kpi(p, "units") == float(lv.qty[lv.qty > 0].sum())


def test_each_level_is_the_balance_of_the_latest_movement(model):
    lv = model.stock_levels().set_index("ProductId")
    st = model.st[model.st.ProductId.isin(model.products.ProductKey)]
    for pid in list(lv.index[:40]) + list(lv.index[-40:]):
        last = st[st.ProductId == pid].sort_values("StockKey").iloc[-1]
        assert lv.qty[pid] == last.CurrentBalance and lv.last_move[pid] == last.date
        assert lv.idle[pid] == max(0, (model.asof - last.date).days)


def test_movements_agree_with_the_suppliers_page(model):
    p, s = _page(model), pages.build("suppliers", {}, model)
    assert _kpi(p, "units_received") == _kpi(s, "units_received") == model.units_received(model.st)
    assert _kpi(p, "bought_vs_sold") == _kpi(s, "bought_vs_sold")
    assert _kpi(p, "units_sold") == model.units_sold_stock(model.st)
    chart = next(v for v in p["visuals"] if v["id"] == "in_out_by_month")
    assert sum(x or 0 for x in chart["series"][0]["data"]) == _kpi(p, "units_received")


def test_dormant_and_days_left_follow_their_definition(model):
    p, lv = _page(model), model.stock_levels()
    dormant = lv[(lv.qty > 0) & (lv.idle >= core.DORMANT_DAYS)]
    assert _kpi(p, "dormant") == len(dormant)
    short = next(v for v in p["visuals"] if v["id"] == "running_out")
    by_name = lv[(lv.qty > 0) & (lv.sold30 > 0)].assign(days=lambda d: d.qty / (d.sold30 / 30))
    assert short["series"][0]["data"][0] == round(float(by_name.days.min()), 1)
    assert short["series"][0]["data"] == sorted(short["series"][0]["data"])


def test_family_filter_narrows_levels_and_movements(model):
    fam = model.stock_levels().Famille.value_counts().index[1]
    p, lv = _page(model, {"famille": [fam]}), model.stock_levels()
    assert _kpi(p, "in_stock") == int(((lv.Famille == fam) & (lv.qty > 0)).sum())
    assert _kpi(p, "units_received") == model.units_received(model.st[model.st.Famille == fam])


def test_page_is_listed_and_keeps_a_place_for_its_models(client):
    meta = client.get("/api/meta").json()
    assert "stock" in [x["id"] for x in meta["pages"]]
    models = client.get("/api/ml/models?page=stock").json()
    assert models and all(m["status"] != "ready" for m in models)              # the stock models are not installed: a reserved place, no number
