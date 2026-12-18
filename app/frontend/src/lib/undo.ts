import { toast } from 'sonner'
import { api } from './api'

/** After a delete: a toast with « Annuler » that takes the item back out of the corbeille.
 *  `trashId` is what the delete returned; without one (nothing was moved), a plain toast. */
export function deletedToast(message: string, trashId: string | null | undefined, onRestored?: () => void) {
  if (!trashId) { toast.success(message); return }
  toast.success(message, {
    description: 'Récupérable dans la Corbeille (menu de gauche).',
    duration: 10000,
    action: {
      label: 'Annuler',
      onClick: async () => {
        try {
          await api.restoreTrashItem(trashId)
          toast.success('Suppression annulée')
          onRestored?.()
        } catch (e) { toast.error((e as Error).message) }
      },
    },
  })
}
