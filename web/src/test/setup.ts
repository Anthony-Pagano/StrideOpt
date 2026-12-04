import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, vi } from "vitest";
import { mockServer } from "../mocks/server";

// `findBy…` and `waitFor` give up after 1 s by default, which a busy machine running the suite in
// parallel can exceed; 5 s for every test, so none sets its own.
configure({ asyncUtilTimeout: 5000 });

// MSW 3 renamed `onUnhandledRequest` to `onUnhandledFrame`.
beforeAll(() => {
  mockServer.listen({ onUnhandledFrame: "error" });
});
afterEach(() => {
  mockServer.resetHandlers();
});
afterAll(() => {
  mockServer.close();
});

Object.defineProperty(window, "matchMedia", {
  writable: true,
  configurable: true,
  value: vi.fn().mockImplementation((query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(() => false),
  })),
});

afterEach(() => {
  cleanup();
});

// jsdom has no modal <dialog> support; mimic showModal/close with the open attribute.
HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
  this.setAttribute("open", "");
};
HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
  this.removeAttribute("open");
};
