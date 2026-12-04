"""Initialize PostgreSQL schema before a Gunicorn worker accepts traffic."""

def post_worker_init(worker):
    import app as service
    if not service.DATABASE_URL:
        worker.log.warning('Veltrix: PostgreSQL not configured')
        return
    try:
        service.schema()
        with service.tx() as c:
            service.sql(c,'SELECT 1 FROM veltrix_vk_communities LIMIT 1')
            service.sql(c,'SELECT 1 FROM veltrix_vk_inbox LIMIT 1')
            service.sql(c,'SELECT 1 FROM veltrix_subscriptions LIMIT 1')
            service.sql(c,'SELECT 1 FROM veltrix_sandbox_orders LIMIT 1')
            service.sql(c,'SELECT 1 FROM veltrix_worker_health LIMIT 1')
        worker.log.info('Veltrix: PostgreSQL schema verified')
    except Exception:
        worker.log.error('Veltrix: PostgreSQL schema initialization failed')
        raise RuntimeError('Veltrix database not ready') from None
