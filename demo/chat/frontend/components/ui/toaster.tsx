'use client'

import { useToast } from '@/hooks/use-toast'
import {
  Toast,
  ToastClose,
  ToastDescription,
  ToastProvider,
  ToastTitle,
  ToastViewport,
} from '@/components/ui/toast'

export function Toaster() {
  const { toasts } = useToast()
  const renderToasts = (placement: 'system' | 'user') =>
    toasts
      .filter((toast) => (toast.placement || 'user') === placement)
      .map(function ({ id, title, description, action, placement: _placement, ...props }) {
        return (
          <Toast key={id} {...props}>
            <div className="grid min-w-0 flex-1 gap-1">
              {title && <ToastTitle>{title}</ToastTitle>}
              {description && (
                <ToastDescription>{description}</ToastDescription>
              )}
            </div>
            {action}
            <ToastClose />
          </Toast>
        )
      })

  return (
    <>
      <ToastProvider>
        {renderToasts('system')}
        <ToastViewport placement="system" />
      </ToastProvider>
      <ToastProvider>
        {renderToasts('user')}
        <ToastViewport placement="user" />
      </ToastProvider>
    </>
  )
}
