package logging

import (
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"
)

const ringSize = 80

// Config controls agent logging destination and retention.
type Config struct {
	Target    string // journald (stderr, default) or file
	File      string
	Level     string // debug, info, warn, error
	MaxSizeMB int
	MaxFiles  int
}

// Logger is a small structured logfmt logger with an in-memory tail buffer.
type Logger struct {
	mu       sync.Mutex
	out      io.Writer
	file     *os.File
	filePath string
	fileSize int64
	maxBytes int64
	maxFiles int
	level    int

	ringMu sync.Mutex
	ring   []string
}

var levelValues = map[string]int{
	"debug": 0,
	"info":  1,
	"warn":  2,
	"error": 3,
}

func parseLevel(value string) int {
	if parsed, ok := levelValues[strings.ToLower(strings.TrimSpace(value))]; ok {
		return parsed
	}
	return levelValues["info"]
}

// New opens the configured log target. Default target is journald (stderr).
func New(cfg Config) (*Logger, error) {
	target := strings.ToLower(strings.TrimSpace(cfg.Target))
	if target == "" {
		target = "journald"
	}
	logger := &Logger{
		out:   os.Stderr,
		level: parseLevel(cfg.Level),
	}
	if target == "journald" {
		return logger, nil
	}
	if target != "file" {
		return nil, fmt.Errorf("unknown log target %q", target)
	}
	if strings.TrimSpace(cfg.File) == "" {
		return nil, fmt.Errorf("log file path is required for file target")
	}
	if err := os.MkdirAll(filepath.Dir(cfg.File), 0o700); err != nil {
		return nil, err
	}
	file, err := os.OpenFile(cfg.File, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o640)
	if err != nil {
		return nil, err
	}
	size := int64(0)
	if info, err := file.Stat(); err == nil {
		size = info.Size()
	}
	maxMB := cfg.MaxSizeMB
	if maxMB <= 0 {
		maxMB = 10
	}
	maxFiles := cfg.MaxFiles
	if maxFiles <= 0 {
		maxFiles = 5
	}
	logger.out = file
	logger.file = file
	logger.filePath = cfg.File
	logger.fileSize = size
	logger.maxBytes = int64(maxMB) * 1024 * 1024
	logger.maxFiles = maxFiles
	return logger, nil
}

func formatValue(value interface{}) string {
	switch v := value.(type) {
	case string:
		return strconv.Quote(v)
	case error:
		return strconv.Quote(v.Error())
	default:
		return fmt.Sprintf("%v", v)
	}
}

func cleanLine(value string) string {
	value = strings.ReplaceAll(value, "\r", "\\r")
	value = strings.ReplaceAll(value, "\n", "\\n")
	return value
}

func (l *Logger) format(level, msg string, args ...interface{}) string {
	var b strings.Builder
	b.WriteString("time=")
	b.WriteString(time.Now().UTC().Format(time.RFC3339))
	b.WriteString(" level=")
	b.WriteString(level)
	b.WriteString(" msg=")
	b.WriteString(strconv.Quote(cleanLine(msg)))
	for i := 0; i+1 < len(args); i += 2 {
		b.WriteByte(' ')
		b.WriteString(fmt.Sprint(args[i]))
		b.WriteByte('=')
		value := cleanLine(formatValue(args[i+1]))
		if strings.HasPrefix(value, "\"") {
			b.WriteString(value)
		} else {
			b.WriteString(strconv.Quote(value))
		}
	}
	return b.String()
}

func (l *Logger) rotateIfNeeded(nextBytes int64) {
	if l.file == nil || l.fileSize+nextBytes <= l.maxBytes {
		return
	}
	_ = l.file.Close()
	for i := l.maxFiles - 1; i >= 1; i-- {
		oldPath := fmt.Sprintf("%s.%d", l.filePath, i)
		newPath := fmt.Sprintf("%s.%d", l.filePath, i+1)
		_ = os.Rename(oldPath, newPath)
	}
	_ = os.Rename(l.filePath, l.filePath+".1")
	file, err := os.OpenFile(l.filePath, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o640)
	if err == nil {
		l.file = file
		l.out = file
		l.fileSize = 0
	}
}

func (l *Logger) log(level int, name, msg string, args ...interface{}) {
	if l == nil || level < l.level {
		return
	}
	line := l.format(name, msg, args...)
	line += "\n"
	l.mu.Lock()
	if l.file != nil {
		l.rotateIfNeeded(int64(len(line)))
		if l.file != nil {
			_, _ = io.WriteString(l.file, line)
			l.fileSize += int64(len(line))
		}
	} else {
		_, _ = io.WriteString(l.out, line)
	}
	l.mu.Unlock()

	l.ringMu.Lock()
	l.ring = append(l.ring, strings.TrimSuffix(line, "\n"))
	if len(l.ring) > ringSize {
		l.ring = l.ring[len(l.ring)-ringSize:]
	}
	l.ringMu.Unlock()
}

// Debug writes a debug message.
func (l *Logger) Debug(msg string, args ...interface{}) { l.log(0, "DEBUG", msg, args...) }

// Info writes an info message.
func (l *Logger) Info(msg string, args ...interface{}) { l.log(1, "INFO", msg, args...) }

// Warn writes a warning message.
func (l *Logger) Warn(msg string, args ...interface{}) { l.log(2, "WARN", msg, args...) }

// Error writes an error message.
func (l *Logger) Error(msg string, args ...interface{}) { l.log(3, "ERROR", msg, args...) }

// Recent returns a copy of the in-memory log tail.
func (l *Logger) Recent() []string {
	if l == nil {
		return nil
	}
	l.ringMu.Lock()
	defer l.ringMu.Unlock()
	out := make([]string, len(l.ring))
	copy(out, l.ring)
	return out
}

// Close closes the underlying log file, if any.
func (l *Logger) Close() error {
	if l == nil {
		return nil
	}
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.file != nil {
		err := l.file.Close()
		l.file = nil
		return err
	}
	return nil
}
