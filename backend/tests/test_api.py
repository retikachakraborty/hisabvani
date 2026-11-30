import os
from sqlalchemy import event
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import Base, engine
from app.main import app


def reset_db():
    os.environ["AUTO_SEED_DEMO"] = "false"
    get_settings.cache_clear()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def client() -> TestClient:
    reset_db()
    return TestClient(app)


def test_health_and_session_lifecycle():
    with client() as test:
        assert test.get('/health').json()['status'] == 'ok'
        started = test.post('/api/sessions/start').json()
        assert started['status'] == 'active'
        assert test.post(f"/api/sessions/{started['id']}/pause").json()['status'] == 'paused'
        assert test.post(f"/api/sessions/{started['id']}/resume").json()['status'] == 'active'
        assert test.post(f"/api/sessions/{started['id']}/end").json()['status'] == 'ended'


def test_dashboard_uses_fresh_summary_balances():
    with client() as test:
        supplier = test.post('/api/suppliers', json={'name': 'Kishan'}).json()
        purchase = test.post('/api/transactions', json={
            'type': 'purchase', 'amount': 125, 'payment_method': 'credit', 'supplier_id': supplier['id'],
        }).json()
        test.post(f"/api/transactions/{purchase['id']}/confirm")
        dashboard = test.get('/api/dashboard')
        assert dashboard.status_code == 200
        assert float(dashboard.json()['supplier_payable']) == 125


def test_credit_repayment_inventory_and_reports():
    with client() as test:
        customer = test.post('/api/customers', json={'name': 'Ramesh'}).json()
        product = test.post('/api/products', json={'name': 'Rice', 'unit': 'kg', 'stock_quantity': 10, 'selling_price': 50, 'cost_price': 35}).json()
        sale = test.post('/api/transactions', json={'type': 'sale', 'amount': 500, 'payment_method': 'credit', 'customer_id': customer['id'], 'items': [{'product_id': product['id'], 'quantity': 2, 'unit_price': 50}]}).json()
        assert test.get('/api/reports/daily').json()['total_sales'] == 0
        assert test.post(f"/api/transactions/{sale['id']}/confirm").status_code == 200
        assert float(test.get('/api/products').json()[0]['stock_quantity']) == 8
        assert float(test.get(f"/api/customers/{customer['id']}/ledger").json()['remaining_balance']) == 500
        repayment = test.post('/api/transactions', json={'type': 'payment', 'amount': 200, 'customer_id': customer['id'], 'payment_method': 'cash'}).json()
        test.post(f"/api/transactions/{repayment['id']}/confirm")
        assert float(test.get(f"/api/customers/{customer['id']}/ledger").json()['remaining_balance']) == 300
        rejected = test.post('/api/transactions', json={'type': 'expense', 'amount': 99, 'payment_method': 'cash'}).json()
        assert test.post(f"/api/transactions/{rejected['id']}/reject").json()['status'] == 'rejected'
        report = test.get('/api/reports/daily').json()
        assert float(report['total_sales']) == 500
        analytics = test.get('/api/reports/analytics?range=today').json()
        assert float(analytics['time_series'][-1]['gross_profit']) == 430
        khata_summary = test.get('/api/khata/summary').json()
        assert float(khata_summary['today_sales']) == 500
        assert float(khata_summary['today_gross_profit']) == 430
        assert float(khata_summary['today_net_profit']) == 430
        assert float(khata_summary['outstanding_credit']) == 300
        assert test.get('/api/reports/export/excel').headers['content-type'].startswith('application/vnd.openxmlformats')
        assert test.get('/api/reports/export/pdf').headers['content-type'].startswith('application/pdf')


def test_party_list_balances_are_aggregated_in_constant_queries():
    with client() as test:
        customer = test.post('/api/customers', json={'name': 'Ramesh'}).json()
        supplier = test.post('/api/suppliers', json={'name': 'Kishan'}).json()
        sale = test.post('/api/transactions', json={
            'type': 'sale', 'amount': 500, 'payment_method': 'credit', 'customer_id': customer['id'],
        }).json()
        test.post(f"/api/transactions/{sale['id']}/confirm")
        payment = test.post('/api/transactions', json={
            'type': 'payment', 'amount': 200, 'payment_method': 'cash', 'customer_id': customer['id'],
        }).json()
        test.post(f"/api/transactions/{payment['id']}/confirm")
        purchase = test.post('/api/transactions', json={
            'type': 'purchase', 'amount': 900, 'payment_method': 'credit', 'supplier_id': supplier['id'],
        }).json()
        test.post(f"/api/transactions/{purchase['id']}/confirm")
        supplier_payment = test.post('/api/transactions', json={
            'type': 'payment', 'amount': 400, 'payment_method': 'cash', 'supplier_id': supplier['id'],
        }).json()
        test.post(f"/api/transactions/{supplier_payment['id']}/confirm")

        query_counts = {'count': 0}

        def count_query(*_args):
            query_counts['count'] += 1

        event.listen(engine, 'before_cursor_execute', count_query)
        try:
            customers = test.get('/api/customers').json()
        finally:
            event.remove(engine, 'before_cursor_execute', count_query)
        assert query_counts['count'] == 2  # shop lookup + one aggregate customer query
        assert float(customers[0]['outstanding_balance']) == 300

        query_counts['count'] = 0
        event.listen(engine, 'before_cursor_execute', count_query)
        try:
            suppliers = test.get('/api/suppliers').json()
        finally:
            event.remove(engine, 'before_cursor_execute', count_query)
        assert query_counts['count'] == 2  # shop lookup + one aggregate supplier query
        assert float(suppliers[0]['payable_balance']) == 500


def test_invalid_incomplete_transaction_needs_clarification():
    with client() as test:
        item = test.post('/api/transactions', json={'type': 'sale', 'clarification_needed': True}).json()
        response = test.post(f"/api/transactions/{item['id']}/confirm")
        assert response.status_code == 422
        assert test.post('/api/voice/transcribe', files={'audio': ('empty.webm', b'', 'audio/webm')}).status_code == 422
        assert test.post('/api/voice/transcribe', files={'audio': ('segment.webm', b'audio', 'audio/webm')}).status_code == 503


def test_supplier_lifecycle_and_ledger():
    with client() as test:
        # Create supplier
        supp = test.post('/api/suppliers', json={'name': 'Kishan Trader', 'phone': '9876543210', 'contact_info': 'Wholesale Dal'}).json()
        assert supp['id'] is not None
        assert supp['name'] == 'Kishan Trader'

        # Edit supplier
        updated = test.patch(f"/api/suppliers/{supp['id']}", json={'name': 'Kishan Wholesale', 'phone': '9876543210', 'contact_info': 'Grains'}).json()
        assert updated['name'] == 'Kishan Wholesale'

        # Purchase on credit
        product = test.post('/api/products', json={'name': 'Toor Dal', 'unit': 'kg', 'stock_quantity': 5, 'selling_price': 120, 'cost_price': 90}).json()
        txn = test.post('/api/transactions', json={
            'type': 'purchase',
            'amount': 900,
            'payment_method': 'credit',
            'supplier_id': supp['id'],
            'items': [{'product_id': product['id'], 'quantity': 10, 'unit_price': 90, 'adjustment_direction': 'increase'}]
        }).json()
        test.post(f"/api/transactions/{txn['id']}/confirm")

        # Check product inventory increase
        p_updated = test.get('/api/products').json()[0]
        assert float(p_updated['stock_quantity']) == 15

        # Check ledger
        ledger = test.get(f"/api/suppliers/{supp['id']}/ledger").json()
        assert float(ledger['remaining_payable']) == 900
        assert float(ledger['total_purchased']) == 900

        # Repay supplier
        payment = test.post('/api/transactions', json={
            'type': 'payment',
            'amount': 400,
            'payment_method': 'cash',
            'supplier_id': supp['id']
        }).json()
        test.post(f"/api/transactions/{payment['id']}/confirm")

        ledger_after = test.get(f"/api/suppliers/{supp['id']}/ledger").json()
        assert float(ledger_after['remaining_payable']) == 500


def test_analytics_and_stock_history():
    with client() as test:
        # Create product and stock adjustment
        prod = test.post('/api/products', json={'name': 'Sugar', 'unit': 'kg', 'stock_quantity': 3, 'selling_price': 45, 'cost_price': 38}).json()

        # Filter low stock
        low_stock = test.get('/api/products?low_stock_only=true').json()
        assert len(low_stock) == 1
        assert low_stock[0]['id'] == prod['id']

        # Stock adjustment
        adj = test.post('/api/transactions', json={
            'type': 'stock_adjustment',
            'items': [{'product_id': prod['id'], 'quantity': 2, 'adjustment_direction': 'decrease'}]
        }).json()
        assert adj['items'][0]['product_name'] == 'Sugar'
        assert test.get('/api/transactions/pending').json()[0]['items'][0]['product_name'] == 'Sugar'
        test.post(f"/api/transactions/{adj['id']}/confirm")

        history = test.get(f"/api/products/{prod['id']}/stock-history").json()
        assert len(history) == 1

        # Analytics report
        analytics = test.get('/api/reports/analytics?range=today').json()
        assert 'total_sales' in analytics
        assert 'time_series' in analytics
        assert analytics['low_stock_count'] >= 1


def test_shop_settings_update():
    with client() as test:
        shop = test.get('/api/shop').json()
        assert shop['low_stock_threshold'] == 5

        updated = test.patch('/api/shop', json={
            'low_stock_threshold': 10,
            'spoken_confirmations': False,
            'preferred_language': 'Bengali'
        }).json()
        assert updated['low_stock_threshold'] == 10
        assert updated['spoken_confirmations'] is False
        assert updated['preferred_language'] == 'Bengali'
