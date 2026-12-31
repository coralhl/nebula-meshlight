//go:build windows

package main

import (
	"fmt"
	"os"
)

func installGUIUpdateBinary(data []byte) (string, error) {
	exe, err := os.Executable()
	if err != nil {
		return "", err
	}
	target := exe + ".new.exe"
	if err := os.WriteFile(target, data, 0o755); err != nil {
		return "", fmt.Errorf("не удалось сохранить %s: %w", target, err)
	}
	return fmt.Sprintf(
		"Новая версия сохранена в %s. Закройте GUI, замените текущий exe этим файлом и запустите заново.",
		target,
	), nil
}

func restartGUIApplication() error {
	return fmt.Errorf("автоматический перезапуск GUI на Windows не поддерживается")
}
