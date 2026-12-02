import React from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { Link, MemoryRouter } from 'react-router-dom';
import { LocalApplicationShell } from './LocalApplicationShell';

jest.mock('../context/LocalSessionContext', () => ({
  useLocalSession: () => ({
    user: null,
    onboarding: null,
    busy: false,
    operation: null,
    errorOperation: null,
    error: null,
    logout: jest.fn(),
  }),
}));

jest.mock('../context/AuthContext', () => ({
  useAuth: () => ({
    user: null,
    isAuthenticated: false,
    logout: jest.fn(),
  }),
}));

test('route changes close navigation and move focus to the main landmark', () => {
  render(
    <MemoryRouter
      initialEntries={['/first']}
      future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
    >
      <LocalApplicationShell>
        <Link to="/second">Open second page</Link>
      </LocalApplicationShell>
    </MemoryRouter>,
  );

  const main = screen.getByRole('main');
  const menu = screen.getByRole('button', { name: 'Open navigation' });
  expect(document.body).toHaveFocus();

  fireEvent.click(menu);
  expect(screen.getByRole('button', { name: 'Close navigation' })).toHaveAttribute(
    'aria-expanded',
    'true',
  );

  fireEvent.click(screen.getByRole('link', { name: 'Open second page' }));
  expect(screen.getByRole('button', { name: 'Open navigation' })).toHaveAttribute(
    'aria-expanded',
    'false',
  );
  expect(main).toHaveFocus();
});
