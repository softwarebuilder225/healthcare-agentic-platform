import logging
from pydantic import BaseModel
from sqlalchemy import select

from common.db.dependencies import DBSession
from common.models.api_models import StandardResponse, ResponseStatus
from common.sqlalchemy_models.my_trials._general.data_hub import MyTrialsDataHub

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)


class DeleteDataHubItemForm(BaseModel):
	user_id: int
	org_id: int
	id: int


async def handler(form: DeleteDataHubItemForm, db: DBSession):
	try:
		q = select(MyTrialsDataHub).where(
			MyTrialsDataHub.id == form.id,
			MyTrialsDataHub.org_id == form.org_id
		)
		item = (await db.execute(q)).scalar_one_or_none()
		if not item:
			return StandardResponse(
				status=ResponseStatus.ERROR,
				message="Data hub item not found",
				data=None
			)

		await db.delete(item)
		await db.commit()

		return StandardResponse(
			status=ResponseStatus.SUCCESS,
			message="Data hub item deleted",
			data={"id": form.id}
		)
	except Exception as e:
		logger.error(f"Error deleting data hub item: {str(e)}")
		await db.rollback()
		return StandardResponse(
			status=ResponseStatus.ERROR,
			message=f"Error deleting data hub item: {str(e)}",
			data=None
		)


if __name__ == "__main__":
	from common.utils.utils_test import test_handler

	req = DeleteDataHubItemForm(user_id=1, org_id=1, id=1)
	print(test_handler(handler, req, stage='dev'))
