(function () {
    const storageKey = 'jobtrack-theme';
    const systemTheme = window.matchMedia('(prefers-color-scheme: dark)');

    function getTheme() {
        const savedTheme = localStorage.getItem(storageKey);
        if (savedTheme === 'light' || savedTheme === 'dark') {
            return savedTheme;
        }
        return systemTheme.matches ? 'dark' : 'light';
    }

    function applyTheme(theme) {
        document.documentElement.setAttribute('data-theme', theme);
    }

    applyTheme(getTheme());

    window.toggleTheme = function () {
        const currentTheme = document.documentElement.getAttribute('data-theme');
        const nextTheme = currentTheme === 'dark' ? 'light' : 'dark';
        localStorage.setItem(storageKey, nextTheme);
        applyTheme(nextTheme);
        updateThemeButtons(nextTheme);
    };

    window.updateThemeButtons = function (theme) {
        document.querySelectorAll('[data-theme-toggle]').forEach(function (button) {
            const icon = button.querySelector('[data-theme-icon]');
            const label = button.querySelector('[data-theme-label]');
            const isDark = theme === 'dark';

            if (icon) icon.setAttribute('data-lucide', isDark ? 'sun' : 'moon');
            if (label) label.textContent = isDark ? 'Light mode' : 'Dark mode';
            button.setAttribute('aria-label', isDark ? 'Switch to light mode' : 'Switch to dark mode');
        });

        if (window.lucide) window.lucide.createIcons();
    };
    systemTheme.addEventListener('change', function (event) {
        if (!localStorage.getItem(storageKey)) {
            const theme = event.matches ? 'dark' : 'light';
            applyTheme(theme);
            updateThemeButtons(theme);
        }
    });

    document.addEventListener('DOMContentLoaded', function () {
        updateThemeButtons(getTheme());
    });
})();
