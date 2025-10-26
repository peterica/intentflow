// IntentFlow Configuration
const CONFIG = {
    // API Configuration
    API: {
        BASE_URL: 'http://localhost:8000',
        ENDPOINTS: {
            HEALTH: '/health',
            VOICE_INFER: '/voice/infer'
        },
        TIMEOUT: 30000, // 30 seconds
        RETRY_ATTEMPTS: 3
    },

    // Audio Configuration
    AUDIO: {
        SAMPLE_RATE: 16000,
        CHANNELS: 1,
        SUPPORTED_FORMATS: ['wav', 'mp3', 'ogg', 'webm'],
        MAX_RECORDING_TIME: 300000, // 5 minutes
        DEFAULT_FORMAT: 'webm'
    },

    // UI Configuration
    UI: {
        THEME: {
            DEFAULT: 'light',
            STORAGE_KEY: 'intentflow_theme'
        },
        HISTORY: {
            MAX_ITEMS: 50,
            STORAGE_KEY: 'intentflow_history'
        },
        SETTINGS: {
            STORAGE_KEY: 'intentflow_settings'
        }
    },

    // Default Settings
    DEFAULT_SETTINGS: {
        apiUrl: 'http://localhost:8000',
        topK: 5,
        showCandidates: true,
        showMeta: false,
        autoPlay: true
    },

    // Feature Flags
    FEATURES: {
        FILE_UPLOAD: true,
        HISTORY_EXPORT: true,
        DARK_MODE: true,
        AUTO_HEALTH_CHECK: true
    },

    // Version
    VERSION: '0.1.0'
};

// Make config available globally
window.IntentFlowConfig = CONFIG;
