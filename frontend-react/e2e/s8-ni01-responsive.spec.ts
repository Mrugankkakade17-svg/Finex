import { expect, test } from '@playwright/test';

const widths = [320, 360, 390, 768, 1024, 1280, 1440];

test('login shell remains keyboard accessible and fits the required viewport widths', async ({
  page,
}) => {
  await page.goto('/login');
  await expect(page.getByRole('heading', { name: 'Choose a local persona' })).toBeVisible();

  await page.keyboard.press('Tab');
  const skipLink = page.getByRole('link', { name: 'Skip to content' });
  await expect(skipLink).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('main')).toBeFocused();
  await page.evaluate(() => window.scrollTo(0, 0));

  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    await expect(page.getByRole('heading', { name: 'Choose a local persona' })).toBeVisible();

    const dimensions = await page.evaluate(() => ({
      viewport: document.documentElement.clientWidth,
      page: document.documentElement.scrollWidth,
      body: document.body.scrollWidth,
    }));
    expect(dimensions.page, `document overflow at ${width}px: ${JSON.stringify(dimensions)}`).toBeLessThanOrEqual(
      dimensions.viewport,
    );
    expect(dimensions.body, `body overflow at ${width}px: ${JSON.stringify(dimensions)}`).toBeLessThanOrEqual(
      dimensions.viewport,
    );

    const menu = page.getByRole('button', { name: 'Open navigation' });
    if (width <= 860) {
      await expect(menu).toBeVisible();
    } else {
      await expect(menu).toBeHidden();
    }

    if (widths.includes(width)) {
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({
        path: `../docs/evidence/images/login-${width}px.png`,
        fullPage: true,
      });
    }
  }

  await page.setViewportSize({ width: 320, height: 900 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.getByRole('button', { name: 'Open navigation' }).click();
  await expect(page.getByRole('button', { name: 'Close navigation' })).toHaveAttribute(
    'aria-expanded',
    'true',
  );
  await expect
    .poll(() =>
      page.locator('#local-navigation').evaluate((el) => getComputedStyle(el).opacity),
    )
    .toBe('1');
  await page.screenshot({
    path: '../docs/evidence/images/navigation-open-320px.png',
    fullPage: true,
  });
  await page.getByRole('link', { name: 'Pilot consent' }).click();
  await expect(page).toHaveURL(/\/pilot\/consent$/);
  await expect(page.getByRole('button', { name: 'Open navigation' })).toHaveAttribute(
    'aria-expanded',
    'false',
  );
  await expect(page.getByRole('main')).toBeFocused();
});

test('honors reduced motion and keeps shared link and action colors above AA contrast', async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/login');

  const motion = await page.evaluate(() => ({
    scrollBehavior: getComputedStyle(document.documentElement).scrollBehavior,
    transitionDuration: getComputedStyle(document.body).transitionDuration,
    animationDuration: getComputedStyle(document.body).animationDuration,
  }));
  expect(motion.scrollBehavior).toBe('auto');
  const durationSeconds = (duration: string) => {
    const value = Number.parseFloat(duration);
    return duration.trim().endsWith('ms') ? value / 1000 : value;
  };
  expect(durationSeconds(motion.transitionDuration)).toBeLessThanOrEqual(0.001);
  expect(durationSeconds(motion.animationDuration)).toBeLessThanOrEqual(0.001);

  const contrast = async () =>
    page.evaluate(() => {
      const parse = (value: string) => {
        const hex = value.trim().replace(/^#/, '');
        const normalized = hex.length === 3 ? [...hex].map((part) => part + part).join('') : hex;
        return [0, 2, 4].map((offset) => Number.parseInt(normalized.slice(offset, offset + 2), 16) / 255);
      };
      const luminance = (color: string) => {
        const channels = parse(color).map((channel) =>
          channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4,
        );
        return channels[0] * 0.2126 + channels[1] * 0.7152 + channels[2] * 0.0722;
      };
      const root = getComputedStyle(document.querySelector('.local-app')!);
      const background = luminance(root.getPropertyValue('--color-background'));
      const ratio = (foreground: string, backdrop: number) => {
        const light = luminance(foreground);
        return (Math.max(light, backdrop) + 0.05) / (Math.min(light, backdrop) + 0.05);
      };
      return {
        link: ratio(root.getPropertyValue('--color-link'), background),
        action: ratio(root.getPropertyValue('--color-on-action'), luminance(root.getPropertyValue('--color-action'))),
      };
    });

  const light = await contrast();
  expect(light.link).toBeGreaterThanOrEqual(4.5);
  expect(light.action).toBeGreaterThanOrEqual(4.5);

  await page.getByRole('switch', { name: 'Toggle Dark Mode' }).click();
  const dark = await contrast();
  expect(dark.link).toBeGreaterThanOrEqual(4.5);
  expect(dark.action).toBeGreaterThanOrEqual(4.5);
});

test('login shell has no axe WCAG 2.2 A/AA violations', async ({ page }) => {
  await page.goto('/login');
  await page.addScriptTag({ path: require.resolve('axe-core/axe.min.js') });
  await expect
    .poll(() =>
      page.evaluate(() =>
        ['.gme-hero__content', '.local-card'].every((selector) => {
          const el = document.querySelector(selector);
          return !el || getComputedStyle(el).opacity === '1';
        }),
      ),
    )
    .toBe(true);

  const audit = () =>
    page.evaluate(async () => {
      const axe = (window as any).axe;
      const results = await axe.run(document, {
        runOnly: {
          type: 'tag',
          values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22a', 'wcag22aa'],
        },
      });
      return results.violations.map((violation: any) => ({
        id: violation.id,
        impact: violation.impact,
        nodes: violation.nodes.map((node: any) => ({
          target: node.target,
          summary: node.failureSummary,
        })),
      }));
    });

  const lightViolations = await audit();
  await page.getByRole('switch', { name: 'Toggle Dark Mode' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await expect
    .poll(() => page.locator('body').evaluate((body) => getComputedStyle(body).backgroundColor))
    .toBe('rgb(17, 24, 21)');
  const darkViolations = await audit();
  expect({ light: lightViolations, dark: darkViolations }).toEqual({ light: [], dark: [] });
});
