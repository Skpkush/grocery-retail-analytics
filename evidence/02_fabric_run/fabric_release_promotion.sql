
    if not exists (select 1 from sys.schemas where name = 'retail')
        exec('create schema retail')
;
    
    if object_id('retail.release_log', 'U') is null
        create table retail.release_log (
            release_id varchar(100), status varchar(20), tables_promoted int,
            detail varchar(4000), logged_at datetime2(6))
;
    
    insert into retail.release_log
        (release_id, status, tables_promoted, detail, logged_at)
    values ('preview', 'blocked', 0,
            '1 failed: it''s a preview',
            cast(sysutcdatetime() as datetime2(6)));
    
    begin try
    begin transaction;
    
    drop table if exists retail.analysis_campaign_tests;
    create table retail.analysis_campaign_tests as select * from retail_staging.analysis_campaign_tests;
    
    
    drop table if exists retail.analysis_promotion_lift;
    create table retail.analysis_promotion_lift as select * from retail_staging.analysis_promotion_lift;
    
    
    drop table if exists retail.dim_campaign;
    create table retail.dim_campaign as select * from retail_staging.dim_campaign;
    
    throw 50000, 'release_fault_after: promotion stopped on purpose after 3 tables', 1;
    
    
    drop table if exists retail.dim_coupon;
    create table retail.dim_coupon as select * from retail_staging.dim_coupon;
    
    
    drop table if exists retail.dim_date;
    create table retail.dim_date as select * from retail_staging.dim_date;
    
    
    drop table if exists retail.dim_household;
    create table retail.dim_household as select * from retail_staging.dim_household;
    
    
    drop table if exists retail.dim_product;
    create table retail.dim_product as select * from retail_staging.dim_product;
    
    
    drop table if exists retail.fct_baskets;
    create table retail.fct_baskets as select * from retail_staging.fct_baskets;
    
    
    drop table if exists retail.fct_campaign_event_weeks;
    create table retail.fct_campaign_event_weeks as select * from retail_staging.fct_campaign_event_weeks;
    
    
    drop table if exists retail.fct_campaign_spend_panel;
    create table retail.fct_campaign_spend_panel as select * from retail_staging.fct_campaign_spend_panel;
    
    
    drop table if exists retail.fct_campaign_targets;
    create table retail.fct_campaign_targets as select * from retail_staging.fct_campaign_targets;
    
    
    drop table if exists retail.fct_coupon_redemptions;
    create table retail.fct_coupon_redemptions as select * from retail_staging.fct_coupon_redemptions;
    
    
    drop table if exists retail.fct_household_rfm_monthly;
    create table retail.fct_household_rfm_monthly as select * from retail_staging.fct_household_rfm_monthly;
    
    
    drop table if exists retail.fct_promotions;
    create table retail.fct_promotions as select * from retail_staging.fct_promotions;
    
    
    drop table if exists retail.fct_sales;
    create table retail.fct_sales as select * from retail_staging.fct_sales;
    
    
    drop table if exists retail.mart_basket_affinity;
    create table retail.mart_basket_affinity as select * from retail_staging.mart_basket_affinity;
    
    
    drop table if exists retail.mart_campaign_did;
    create table retail.mart_campaign_did as select * from retail_staging.mart_campaign_did;
    
    
    drop table if exists retail.mart_coupon_redemption_lookbacks;
    create table retail.mart_coupon_redemption_lookbacks as select * from retail_staging.mart_coupon_redemption_lookbacks;
    
    
    drop table if exists retail.mart_coupon_redemptions;
    create table retail.mart_coupon_redemptions as select * from retail_staging.mart_coupon_redemptions;
    
    
    drop table if exists retail.mart_promotion_pairs;
    create table retail.mart_promotion_pairs as select * from retail_staging.mart_promotion_pairs;
    
    
    drop table if exists retail.mart_revenue_bridge;
    create table retail.mart_revenue_bridge as select * from retail_staging.mart_revenue_bridge;
    
    
    drop table if exists retail.mart_rfm_migration;
    create table retail.mart_rfm_migration as select * from retail_staging.mart_rfm_migration;
    
    
    drop table if exists retail.mart_rfm_segments;
    create table retail.mart_rfm_segments as select * from retail_staging.mart_rfm_segments;
    
    
    drop table if exists retail.pbi_basket_affinity;
    create table retail.pbi_basket_affinity as select * from retail_staging.pbi_basket_affinity;
    
    
    drop table if exists retail.pbi_campaign;
    create table retail.pbi_campaign as select * from retail_staging.pbi_campaign;
    
    
    drop table if exists retail.pbi_campaign_targets;
    create table retail.pbi_campaign_targets as select * from retail_staging.pbi_campaign_targets;
    
    
    drop table if exists retail.pbi_campaign_tests;
    create table retail.pbi_campaign_tests as select * from retail_staging.pbi_campaign_tests;
    
    
    drop table if exists retail.pbi_coupon_redemptions;
    create table retail.pbi_coupon_redemptions as select * from retail_staging.pbi_coupon_redemptions;
    
    
    drop table if exists retail.pbi_date;
    create table retail.pbi_date as select * from retail_staging.pbi_date;
    
    
    drop table if exists retail.pbi_household;
    create table retail.pbi_household as select * from retail_staging.pbi_household;
    
    
    drop table if exists retail.pbi_product;
    create table retail.pbi_product as select * from retail_staging.pbi_product;
    
    
    drop table if exists retail.pbi_promotion_lift;
    create table retail.pbi_promotion_lift as select * from retail_staging.pbi_promotion_lift;
    
    
    drop table if exists retail.pbi_rfm_migration;
    create table retail.pbi_rfm_migration as select * from retail_staging.pbi_rfm_migration;
    
    
    drop table if exists retail.pbi_sales;
    create table retail.pbi_sales as select * from retail_staging.pbi_sales;
    
    
    drop table if exists retail.pbi_store;
    create table retail.pbi_store as select * from retail_staging.pbi_store;
    
    
    drop table if exists retail.pbi_store_access;
    create table retail.pbi_store_access as select * from retail_staging.pbi_store_access;
    
    
    drop table if exists retail.quarantine_transactions;
    create table retail.quarantine_transactions as select * from retail_staging.quarantine_transactions;
    
    
    drop table if exists retail.rls_store_access;
    create table retail.rls_store_access as select * from retail_staging.rls_store_access;
    
    
    
    insert into retail.release_log
        (release_id, status, tables_promoted, detail, logged_at)
    values ('preview', 'promoted', 38,
            'retail_staging -> retail',
            cast(sysutcdatetime() as datetime2(6)));
    commit transaction;
    end try
    begin catch
    if @@trancount > 0 rollback transaction;
    throw;
    end catch

