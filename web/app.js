// IntentFlow Web Test Interface
class IntentFlowApp {
    constructor() {
        this.mediaRecorder = null;
        this.audioChunks = [];
        this.isRecording = false;
        this.recordingStartTime = null;
        this.recordingTimer = null;
        this.history = this.loadHistory();

        // Settings
        this.settings = {
            apiUrl: 'http://localhost:8000',
            topK: 5,
            showCandidates: true,
            showMeta: false,
            autoPlay: true
        };

        this.init();
    }

    init() {
        this.loadSettings();
        this.setupEventListeners();
        this.renderHistory();
        this.initTheme();
        this.checkHealth();
    }

    setupEventListeners() {
        // Recording controls
        document.getElementById('recordBtn').addEventListener('click', () => this.toggleRecording());
        document.getElementById('uploadBtn').addEventListener('click', () => this.triggerFileUpload());
        document.getElementById('fileInput').addEventListener('change', (e) => this.handleFileUpload(e));

        // Result controls
        document.getElementById('clearBtn')?.addEventListener('click', () => this.clearResult());

        // Settings
        document.getElementById('apiUrl').addEventListener('change', (e) => this.updateSetting('apiUrl', e.target.value));
        document.getElementById('topK').addEventListener('change', (e) => this.updateSetting('topK', parseInt(e.target.value)));
        document.getElementById('showCandidates').addEventListener('change', (e) => this.updateSetting('showCandidates', e.target.checked));
        document.getElementById('showMeta').addEventListener('change', (e) => this.updateSetting('showMeta', e.target.checked));
        document.getElementById('autoPlay').addEventListener('change', (e) => this.updateSetting('autoPlay', e.target.checked));

        // History controls
        document.getElementById('clearHistory').addEventListener('click', () => this.clearHistory());
        document.getElementById('exportHistory').addEventListener('click', () => this.exportHistory());

        // Theme toggle
        document.getElementById('themeToggle').addEventListener('click', () => this.toggleTheme());

        // Health check
        document.getElementById('healthCheck').addEventListener('click', (e) => {
            e.preventDefault();
            this.checkHealth();
        });
    }

    // === Recording Functions ===
    async toggleRecording() {
        if (this.isRecording) {
            this.stopRecording();
        } else {
            await this.startRecording();
        }
    }

    async startRecording() {
        try {
            // List available audio devices
            const devices = await navigator.mediaDevices.enumerateDevices();
            const audioInputs = devices.filter(d => d.kind === 'audioinput');
            console.log('Available audio inputs:', audioInputs);

            // Select MacBook Pro built-in microphone (avoid BlackHole virtual device)
            let selectedDevice = audioInputs.find(d => d.label.includes('MacBook Pro') || d.label.includes('Built-in'));
            if (!selectedDevice) {
                selectedDevice = audioInputs.find(d => d.deviceId === 'default');
            }
            if (!selectedDevice && audioInputs.length > 0) {
                selectedDevice = audioInputs[audioInputs.length - 1]; // Use last device as fallback
            }

            console.log('Selected device:', selectedDevice?.label || 'default');

            const stream = await navigator.mediaDevices.getUserMedia({
                audio: {
                    deviceId: selectedDevice ? { exact: selectedDevice.deviceId } : undefined,
                    sampleRate: 48000,  // Use native sample rate
                    channelCount: 1,
                    echoCancellation: false,  // Disable echo cancellation
                    noiseSuppression: false,  // Disable noise suppression
                    autoGainControl: false    // Disable auto gain
                }
            });

            console.log('MediaStream tracks:', stream.getTracks());
            stream.getTracks().forEach(track => {
                console.log('Track:', track.label, 'enabled:', track.enabled, 'muted:', track.muted);
            });

            this.mediaRecorder = new MediaRecorder(stream, {
                mimeType: 'audio/webm;codecs=opus'
            });
            this.audioChunks = [];

            this.mediaRecorder.ondataavailable = (event) => {
                if (event.data.size > 0) {
                    this.audioChunks.push(event.data);
                }
            };

            this.mediaRecorder.onstop = () => {
                this.processRecording();
            };

            this.mediaRecorder.start();
            this.isRecording = true;
            this.recordingStartTime = Date.now();
            this.startRecordingTimer();
            this.updateRecordingUI(true);
            this.showStatus('녹음 중...', 'info');
        } catch (error) {
            console.error('Recording error:', error);
            this.showStatus('마이크 접근 권한이 필요합니다.', 'error');
        }
    }

    stopRecording() {
        if (this.mediaRecorder && this.isRecording) {
            this.mediaRecorder.stop();
            this.mediaRecorder.stream.getTracks().forEach(track => track.stop());
            this.isRecording = false;
            this.stopRecordingTimer();
            this.updateRecordingUI(false);
        }
    }

    startRecordingTimer() {
        const indicator = document.getElementById('recordingIndicator');
        const timeDisplay = indicator.querySelector('.recording-time');
        indicator.style.display = 'flex';

        this.recordingTimer = setInterval(() => {
            const elapsed = Date.now() - this.recordingStartTime;
            const minutes = Math.floor(elapsed / 60000);
            const seconds = Math.floor((elapsed % 60000) / 1000);
            timeDisplay.textContent = `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
        }, 100);
    }

    stopRecordingTimer() {
        if (this.recordingTimer) {
            clearInterval(this.recordingTimer);
            this.recordingTimer = null;
        }
        document.getElementById('recordingIndicator').style.display = 'none';
    }

    updateRecordingUI(isRecording) {
        const btn = document.getElementById('recordBtn');
        const icon = btn.querySelector('.btn-icon');
        const text = btn.querySelector('.btn-text');

        if (isRecording) {
            btn.classList.add('recording');
            icon.textContent = '⏹️';
            text.textContent = '녹음 중지';
        } else {
            btn.classList.remove('recording');
            icon.textContent = '🎤';
            text.textContent = '녹음 시작';
        }
    }

    // === File Upload ===
    triggerFileUpload() {
        document.getElementById('fileInput').click();
    }

    async handleFileUpload(event) {
        const file = event.target.files[0];
        if (!file) return;

        this.showStatus(`파일 업로드 중: ${file.name}`, 'info');

        try {
            const base64Audio = await this.fileToBase64(file);
            const audioFormat = this.getAudioFormat(file.type);
            await this.sendToAPI(base64Audio, audioFormat);
        } catch (error) {
            console.error('File upload error:', error);
            this.showStatus(`파일 업로드 실패: ${error.message}`, 'error');
        }

        // Reset file input
        event.target.value = '';
    }

    getAudioFormat(mimeType) {
        if (mimeType.includes('wav')) return 'wav';
        if (mimeType.includes('mp3')) return 'mp3';
        if (mimeType.includes('ogg')) return 'ogg';
        if (mimeType.includes('webm')) return 'webm';
        return 'wav'; // default
    }

    // === Processing ===
    async processRecording() {
        this.showStatus('음성을 처리 중입니다...', 'info');

        try {
            const audioBlob = new Blob(this.audioChunks, { type: 'audio/webm' });

            // DEBUG: Download original recording
            const url = URL.createObjectURL(audioBlob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `recording_${Date.now()}.webm`;
            a.textContent = '원본 녹음 파일 다운로드';
            a.style.cssText = 'display: block; margin: 10px; padding: 10px; background: #4CAF50; color: white; text-decoration: none; border-radius: 4px; text-align: center;';
            document.getElementById('result').prepend(a);
            console.log('Audio blob size:', audioBlob.size, 'bytes');

            const base64Audio = await this.blobToBase64(audioBlob);
            await this.sendToAPI(base64Audio, 'webm');
        } catch (error) {
            console.error('Processing error:', error);
            this.showStatus(`처리 실패: ${error.message}`, 'error');
        }
    }

    async sendToAPI(base64Audio, audioFormat) {
        try {
            const response = await fetch(`${this.settings.apiUrl}/voice/infer`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    audio_format: audioFormat,
                    bytes: base64Audio,
                    stream: false,
                    top_k: this.settings.topK
                })
            });

            if (!response.ok) {
                const errorText = await response.text();
                throw new Error(`HTTP ${response.status}: ${errorText}`);
            }

            const result = await response.json();
            this.displayResult(result);
            this.addToHistory(result);
            this.showStatus('처리 완료!', 'success');
            setTimeout(() => this.hideStatus(), 2000);
        } catch (error) {
            console.error('API error:', error);
            this.showStatus(`API 오류: ${error.message}`, 'error');
        }
    }

    // === Display Functions ===
    displayResult(result) {
        const resultDiv = document.getElementById('result');
        const transcriptEl = document.getElementById('transcript');
        const replyEl = document.getElementById('reply');
        const audioPlayer = document.getElementById('audioPlayer');
        const candidatesSection = document.getElementById('candidatesSection');
        const candidatesEl = document.getElementById('candidates');
        const metaSection = document.getElementById('metaSection');
        const metaInfo = document.getElementById('metaInfo');

        // Display transcript
        transcriptEl.textContent = result.final_transcript || '(음성 인식 결과 없음)';

        // Display reply
        replyEl.textContent = result.final_reply_text || '(응답 없음)';

        // Display candidates
        if (this.settings.showCandidates && result.candidates && result.candidates.length > 0) {
            candidatesEl.innerHTML = result.candidates
                .map(c => `
                    <div class="candidate-item">
                        <span class="candidate-id">${c.id || 'Unknown'}</span>
                        <span class="candidate-score">${(c.score * 100).toFixed(1)}%</span>
                    </div>
                `)
                .join('');
            candidatesSection.style.display = 'block';
        } else {
            candidatesSection.style.display = 'none';
        }

        // Display TTS audio
        if (result.tts_audio_b64) {
            try {
                const audioBlob = this.base64ToBlob(result.tts_audio_b64, 'audio/wav');
                const audioUrl = URL.createObjectURL(audioBlob);
                audioPlayer.src = audioUrl;

                if (this.settings.autoPlay) {
                    audioPlayer.play().catch(e => console.warn('Auto-play prevented:', e));
                }
            } catch (error) {
                console.error('Audio playback error:', error);
            }
        }

        // Display meta info
        if (this.settings.showMeta) {
            metaInfo.textContent = JSON.stringify(result, null, 2);
            metaSection.style.display = 'block';
        } else {
            metaSection.style.display = 'none';
        }

        resultDiv.style.display = 'block';
    }

    clearResult() {
        document.getElementById('result').style.display = 'none';
        this.hideStatus();
    }

    // === Status Functions ===
    showStatus(message, type = 'info') {
        const statusEl = document.getElementById('status');
        const statusText = statusEl.querySelector('.status-text');
        const statusIcon = statusEl.querySelector('.status-icon');

        statusText.textContent = message;
        statusEl.className = `status ${type}`;

        if (type === 'error') {
            statusIcon.textContent = '❌';
        } else if (type === 'success') {
            statusIcon.textContent = '✅';
        } else {
            statusIcon.textContent = 'ℹ️';
        }

        statusEl.style.display = 'flex';
    }

    hideStatus() {
        document.getElementById('status').style.display = 'none';
    }

    // === History Functions ===
    addToHistory(result) {
        const historyItem = {
            timestamp: new Date().toISOString(),
            transcript: result.final_transcript,
            reply: result.final_reply_text,
            candidates: result.candidates,
            topScore: result.candidates?.[0]?.score
        };

        this.history.unshift(historyItem);

        // Keep only last 50 items
        if (this.history.length > 50) {
            this.history = this.history.slice(0, 50);
        }

        this.saveHistory();
        this.renderHistory();
    }

    renderHistory() {
        const historyList = document.getElementById('historyList');

        if (this.history.length === 0) {
            historyList.innerHTML = '<p class="empty-message">테스트 이력이 없습니다.</p>';
            return;
        }

        historyList.innerHTML = this.history
            .map((item, index) => `
                <div class="history-item" onclick="app.loadHistoryItem(${index})">
                    <div class="history-timestamp">${new Date(item.timestamp).toLocaleString('ko-KR')}</div>
                    <div class="history-transcript">🎤 ${item.transcript}</div>
                    <div class="history-reply">🤖 ${item.reply}</div>
                </div>
            `)
            .join('');
    }

    loadHistoryItem(index) {
        const item = this.history[index];
        const result = {
            final_transcript: item.transcript,
            final_reply_text: item.reply,
            candidates: item.candidates || []
        };
        this.displayResult(result);
    }

    clearHistory() {
        if (confirm('모든 테스트 이력을 삭제하시겠습니까?')) {
            this.history = [];
            this.saveHistory();
            this.renderHistory();
            this.showStatus('이력이 삭제되었습니다.', 'success');
            setTimeout(() => this.hideStatus(), 2000);
        }
    }

    exportHistory() {
        const dataStr = JSON.stringify(this.history, null, 2);
        const dataBlob = new Blob([dataStr], { type: 'application/json' });
        const url = URL.createObjectURL(dataBlob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `intentflow-history-${new Date().toISOString().split('T')[0]}.json`;
        link.click();
        URL.revokeObjectURL(url);

        this.showStatus('이력이 내보내졌습니다.', 'success');
        setTimeout(() => this.hideStatus(), 2000);
    }

    saveHistory() {
        try {
            localStorage.setItem('intentflow_history', JSON.stringify(this.history));
        } catch (error) {
            console.error('Failed to save history:', error);
        }
    }

    loadHistory() {
        try {
            const saved = localStorage.getItem('intentflow_history');
            return saved ? JSON.parse(saved) : [];
        } catch (error) {
            console.error('Failed to load history:', error);
            return [];
        }
    }

    // === Settings Functions ===
    updateSetting(key, value) {
        this.settings[key] = value;
        this.saveSettings();
    }

    saveSettings() {
        try {
            localStorage.setItem('intentflow_settings', JSON.stringify(this.settings));
        } catch (error) {
            console.error('Failed to save settings:', error);
        }
    }

    loadSettings() {
        try {
            const saved = localStorage.getItem('intentflow_settings');
            if (saved) {
                this.settings = { ...this.settings, ...JSON.parse(saved) };

                // Apply to UI
                document.getElementById('apiUrl').value = this.settings.apiUrl;
                document.getElementById('topK').value = this.settings.topK;
                document.getElementById('showCandidates').checked = this.settings.showCandidates;
                document.getElementById('showMeta').checked = this.settings.showMeta;
                document.getElementById('autoPlay').checked = this.settings.autoPlay;
            }
        } catch (error) {
            console.error('Failed to load settings:', error);
        }
    }

    // === Theme Functions ===
    initTheme() {
        const savedTheme = localStorage.getItem('intentflow_theme') || 'light';
        this.setTheme(savedTheme);
    }

    toggleTheme() {
        const currentTheme = document.documentElement.getAttribute('data-theme') || 'light';
        const newTheme = currentTheme === 'light' ? 'dark' : 'light';
        this.setTheme(newTheme);
    }

    setTheme(theme) {
        document.documentElement.setAttribute('data-theme', theme);
        const themeIcon = document.querySelector('.theme-icon');
        themeIcon.textContent = theme === 'light' ? '🌙' : '☀️';
        localStorage.setItem('intentflow_theme', theme);
    }

    // === Health Check ===
    async checkHealth() {
        try {
            const response = await fetch(`${this.settings.apiUrl}/health`);
            if (response.ok) {
                this.showStatus('서버 연결 정상 ✓', 'success');
                setTimeout(() => this.hideStatus(), 2000);
            } else {
                throw new Error(`HTTP ${response.status}`);
            }
        } catch (error) {
            this.showStatus(`서버 연결 실패: ${error.message}`, 'error');
        }
    }

    // === Utility Functions ===
    async blobToBase64(blob) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onloadend = () => {
                const base64 = reader.result.split(',')[1];
                resolve(base64);
            };
            reader.onerror = reject;
            reader.readAsDataURL(blob);
        });
    }

    async fileToBase64(file) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onloadend = () => {
                const base64 = reader.result.split(',')[1];
                resolve(base64);
            };
            reader.onerror = reject;
            reader.readAsDataURL(file);
        });
    }

    base64ToBlob(base64, mimeType) {
        try {
            const byteCharacters = atob(base64);
            const byteNumbers = new Array(byteCharacters.length);
            for (let i = 0; i < byteCharacters.length; i++) {
                byteNumbers[i] = byteCharacters.charCodeAt(i);
            }
            const byteArray = new Uint8Array(byteNumbers);
            return new Blob([byteArray], { type: mimeType });
        } catch (error) {
            console.error('Base64 decode error:', error);
            throw new Error('오디오 디코딩 실패');
        }
    }
}

// Initialize app
let app;
document.addEventListener('DOMContentLoaded', () => {
    app = new IntentFlowApp();
});
