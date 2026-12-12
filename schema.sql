CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    email VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(150) NULL,
    role ENUM('user', 'agency', 'admin') NOT NULL DEFAULT 'user',
    plan_tier ENUM('free', 'pro', 'agency') NOT NULL DEFAULT 'free',
    credit_balance DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS user_api_keys (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    provider ENUM('shopee', 'gemini', 'claude', 'veo', 'luma', 'kling', 'runway', 'tiktok', 'meta', 'youtube') NOT NULL,
    encrypted_key TEXT NOT NULL,
    encrypted_secret TEXT NULL,
    is_valid TINYINT(1) NOT NULL DEFAULT 1,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_user_provider (user_id, provider),
    CONSTRAINT fk_keys_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS shopee_products (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    item_id VARCHAR(64) NOT NULL,
    shop_id VARCHAR(64) NOT NULL,
    title VARCHAR(500) NOT NULL,
    price DECIMAL(10, 2) NULL,
    commission_rate DECIMAL(5, 2) NULL,
    estimated_commission DECIMAL(10, 2) NULL,
    sales_volume INT NOT NULL DEFAULT 0,
    rating DECIMAL(3, 2) NULL,
    opportunity_score INT NOT NULL DEFAULT 0,
    image_urls JSON NULL,
    scraped_reviews JSON NULL,
    affiliate_short_link VARCHAR(500) NULL,
    source_url VARCHAR(800) NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_products_user (user_id),
    CONSTRAINT fk_products_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS video_projects (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    product_id INT NOT NULL,
    title VARCHAR(255) NULL,
    llm_provider VARCHAR(50) NOT NULL DEFAULT 'template',
    video_provider VARCHAR(50) NOT NULL,
    aspect_ratio ENUM('9:16', '1:1', '4:5', '16:9') NOT NULL DEFAULT '9:16',
    voice VARCHAR(40) NOT NULL DEFAULT 'female',
    script_json JSON NULL,
    visual_prompts JSON NULL,
    status ENUM('draft', 'queued', 'processing', 'completed', 'failed') NOT NULL DEFAULT 'draft',
    progress_percent TINYINT UNSIGNED NOT NULL DEFAULT 0,
    current_step VARCHAR(120) NULL,
    estimated_cost_usd DECIMAL(8, 4) NOT NULL DEFAULT 0.0000,
    output_video_url VARCHAR(500) NULL,
    thumbnail_url VARCHAR(500) NULL,
    error_message TEXT NULL,
    retry_count TINYINT UNSIGNED NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_jobs_status (status),
    CONSTRAINT fk_videos_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_videos_product FOREIGN KEY (product_id) REFERENCES shopee_products(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS publish_schedules (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    video_id INT NOT NULL,
    platform ENUM('tiktok', 'facebook_reels', 'youtube_shorts', 'shopee_video') NOT NULL,
    caption TEXT NULL,
    first_comment_link TEXT NULL,
    scheduled_at DATETIME NOT NULL,
    published_at DATETIME NULL,
    status ENUM('scheduled', 'publishing', 'published', 'failed', 'needs_connection') NOT NULL DEFAULT 'scheduled',
    platform_post_id VARCHAR(255) NULL,
    note VARCHAR(500) NULL,
    CONSTRAINT fk_sched_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_sched_video FOREIGN KEY (video_id) REFERENCES video_projects(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS analytics_daily (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    record_date DATE NOT NULL,
    platform VARCHAR(50) NOT NULL,
    views INT NOT NULL DEFAULT 0,
    clicks INT NOT NULL DEFAULT 0,
    orders INT NOT NULL DEFAULT 0,
    commission_thb DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    api_cost_thb DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    origin ENUM('sample', 'manual', 'system') NOT NULL DEFAULT 'manual',
    UNIQUE KEY unique_user_date_platform (user_id, record_date, platform),
    CONSTRAINT fk_analytics_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS video_engines (
    id INT AUTO_INCREMENT PRIMARY KEY,
    code VARCHAR(40) NOT NULL,
    name VARCHAR(120) NOT NULL,
    badge VARCHAR(80) NULL,
    blurb VARCHAR(240) NULL,
    cost_per_sec_usd DECIMAL(8, 4) NOT NULL DEFAULT 0.0000,
    markup_pct DECIMAL(6, 2) NOT NULL DEFAULT 0.00,
    credits_per_clip DECIMAL(8, 2) NOT NULL DEFAULT 1.00,
    sort_order INT NOT NULL DEFAULT 0,
    enabled TINYINT(1) NOT NULL DEFAULT 1,
    needs_key VARCHAR(40) NULL,
    UNIQUE KEY uq_engine_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS audit_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NULL,
    action VARCHAR(80) NOT NULL,
    detail TEXT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_audit_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS short_links (
    id INT AUTO_INCREMENT PRIMARY KEY,
    code VARCHAR(16) NOT NULL,
    user_id INT NOT NULL,
    product_id INT NOT NULL,
    target_url VARCHAR(800) NOT NULL,
    clicks INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_short_code (code),
    CONSTRAINT fk_short_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_short_product FOREIGN KEY (product_id) REFERENCES shopee_products(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
